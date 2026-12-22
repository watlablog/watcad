// Stand-alone interpolation curves and trimmed sheets. The part holds only
// definitions. Borrowed SMLib geometry never crosses the Python boundary.
namespace sheets
{
using Curve = std::unique_ptr<SmCurve>;
using UV = std::array<double, 2>;

Point position(Point value)
{
    if (!metrology::finite(value) || dot(value, value) > 1.e36)
        throw py::value_error("Expected finite 3D coordinates.");
    return value;
}

double magnitude(Point value) { return std::sqrt(dot(value, value)); }

double dimension(double value, double limit = 1e18)
{
    if (!std::isfinite(value) || std::abs(value) <= kDistanceTol || std::abs(value) > limit)
        throw py::value_error("The requested dimension is zero or out of range.");
    return value;
}

// Exact non-analytic curves exist only during a single replay.
struct ResolvedCurve { Curve owner; };

Curve copy_curve(const SmCurve& curve)
{
    SmCurve* copy = nullptr;
    check(curve.Copy(*SmApiGetOrCreateContext(), copy), "Copy curve");
    if (!copy) throw py::value_error("Could not copy the curve.");
    return Curve(copy);
}

Curve spline(const py::dict& spec)
{
    if (spec.contains("resolved"))
        return copy_curve(*spec["resolved"].cast<const ResolvedCurve&>().owner);
    auto points = spec["points"].cast<std::vector<Point>>();
    const bool closed = spec.contains("closed") && spec["closed"].cast<bool>();
    if (points.size() < 2 || points.size() > 4096)
        throw py::value_error("Select 2 to 4096 spline points.");
    if (closed && magnitude(sub(points.front(), points.back())) > kDistanceTol)
        points.push_back(points.front());
    if (closed && points.size() < 4)
        throw py::value_error("A closed spline needs at least three points.");
    if (closed) points.back() = points.front();
    SmTArray<SmPoint3d> data;
    double chord_sum = 0;
    for (size_t i = 0; i < points.size(); ++i)
    {
        data.Add(pt(position(points[i])));
        if (i)
        {
            const auto distance = magnitude(sub(points[i], points[i-1]));
            if (distance <= kDistanceTol) throw py::value_error("Successive spline points must be distinct.");
            chord_sum += distance;
        }
    }
    auto tangent = [&](const char* key) -> std::optional<Point> {
        if (!spec.contains(key) || spec[key].is_none()) return std::nullopt;
        auto t = position(spec[key].cast<Point>());
        if (magnitude(t) <= 1e-10) throw py::value_error("A tangent cannot be zero.");
        return t;
    };
    auto first = tangent("start_tangent"), last = tangent("end_tangent");
    const auto a = unit(sub(points[1], points[0]));
    const auto b = unit(sub(points.back(), points[points.size()-2]));
    SmTArray<SmVector3d> tangents;
    if (closed)
    {
        if (first && last && magnitude(sub(*first, *last)) > kAngleTol)
            throw py::value_error("A closed spline needs identical end tangents.");
        if (!first && !last) first = unit(add(a, b));
        first = last = first ? first : last;
    }
    // End derivatives are defined on the normalized curve parameter.
    // A unit input requests nominal strength, scaled to the model size.
    if (first || last)
    {
        tangents.Add(vec(mul(first.value_or(a), chord_sum)));
        tangents.Add(vec(mul(last.value_or(b), chord_sum)));
    }
    const auto degree = tangents.GetSize() ? 3u : std::min<size_t>(points.size()-1, 3);
    SmBSplineCurve* raw = nullptr;
    const auto status = SmBSplineCurve::CreateInterpolatingCurve(
        *SmApiGetOrCreateContext(), SM_CP_CENTRIPETAL, 3, degree, data, tangents, nullptr, FALSE, raw);
    Curve result(raw);
    check(status, "Spline interpolation");
    return result;
}

double length(SmCurve& curve)
{
    double value;
    check(curve.Length(curve.GetNaturalInterval(), 1e-8, value), "Spline length");
    return dimension(value);
}

py::dict spline3d(const py::dict& spec)
{
    auto curve = spline(spec);
    const auto interval = curve->GetNaturalInterval();
    const int count = std::clamp<int>(py::len(spec["points"]) * 32, 128, 16384);
    std::vector<Point> points;
    for (int i = 0; i <= count; ++i)
    {
        SmPoint3d p;
        check(curve->EvaluatePoint(interval.Evaluate(double(i)/count), p), "Spline display point");
        points.push_back(position(xyz(p)));
    }
    py::dict result;
    result["points"] = points;
    result["length"] = length(*curve);
    return result;
}

py::dict spline_sample(const py::dict& spec, double ratio)
{
    if (!(ratio >= 0. && ratio <= 1.)) throw py::value_error("Curve ratio must be between 0 and 1.");
    auto curve = spline(spec);
    const auto interval = curve->GetNaturalInterval();
    double t = interval.Evaluate(ratio);
    if (ratio > 0. && ratio < 1.)
        check(curve->FindParameterAtArcLength(interval.GetMin(), ratio * length(*curve), t),
              "Spline point at distance");
    SmVector3d values[2];
    check(curve->Evaluate(t, 1, ratio < 1., values, FALSE), "Spline tangent");
    py::dict result;
    result["point"] = position(xyz(values[0]));
    result["tangent"] = unit(xyz(values[1]));
    return result;
}

Curve circular(const py::dict& spec, double start, double span)
{
    const auto frame = read_frame(spec["frame"].cast<py::dict>());
    const auto radius = dimension(spec["radius"].cast<double>());
    if (radius < 0. || !std::isfinite(start) ||
        std::abs(dot(frame.u, frame.v)) > kAngleTol ||
        std::abs(magnitude(frame.u)-1.) > kAngleTol || std::abs(magnitude(frame.v)-1.) > kAngleTol)
        throw py::value_error("Invalid circular profile.");
    const auto n = unit(frame.n());
    const auto u = rotate_vector(frame.u, n, std::fmod(start, 360.)*kPi/180.);
    const auto v = mul(cross(n, u), span > 0 ? 1. : -1.);
    SmBSplineCurve* raw = nullptr;
    const SmPoint3d origin(0., 0., 0.);
    const auto status = std::abs(span) >= 360. - 1e-9
        ? SmApiCreateCircle(origin, radius, raw)
        : SmApiCreateArc(origin, radius, 0., std::abs(span), raw);
    Curve result(raw);
    check(status, "Circular profile");
    check(SmApiTransform(raw, SmAxis2Placement(pt(position(frame.o)), vec(u), vec(v))), "Circle frame");
    return result;
}

Curve profile_curve(const py::dict& spec)
{
    const auto type = spec["kind"].cast<std::string>();
    if (type == "Spline") return spline(spec);
    if (type == "Line")
    {
        const auto p = spec["points"].cast<std::array<Point,2>>();
        dimension(magnitude(sub(position(p[1]), position(p[0]))));
        SmBSplineCurve* raw = nullptr;
        check(SmBSplineCurve::CreateLineSegment(*SmApiGetOrCreateContext(), 3, pt(p[0]), pt(p[1]), raw),
              "Profile line");
        return Curve(raw);
    }
    if (type == "Circle" || type == "Arc")
    {
        const double start = spec.contains("start") ? spec["start"].cast<double>() : 0.;
        const double span = type == "Circle" ? 360. : dimension(spec["end"].cast<double>() - start, 360.00000001);
        return circular(spec, start, span);
    }
    throw py::value_error("Select a supported profile curve.");
}

BrepOwner sheet(const py::dict& spec, int depth = 0);

BrepOwner copy_face(SmBrep* solid, long index, bool from_sheet)
{
    SmTArray<SmFace*> faces, selected;
    check(SmApiGetFaces(solid, faces), "Source solid faces");
    // The ordering of SmApiGetFaces may change on re-import. export_solid
    // persists the original index plus one on each face.
    for (ULONG i = 0; i < faces.GetSize(); ++i)
        if (index >= 0 && (from_sheet ? i : faces[i]->GetUserIndex1()-1) == static_cast<ULONG>(index))
            selected.Add(faces[i]);
    if (selected.GetSize() != 1) throw py::value_error("The face to extract is missing.");
    BrepOwner result(new (*solid->GetContext()) SmBrep());
    check(solid->CopyFaces(selected, result.get(), nullptr, FALSE), "Extract trimmed face");
    return result;
}

#include "sheet_edit.inc"

BrepOwner extract(const py::dict& spec, int depth)
{
    const bool from_sheet = spec.contains("source");
    auto solid = from_sheet ? sheet(spec["source"].cast<py::dict>(), depth + 1)
                            : import_solid(1, spec["solid"].cast<std::string>());
    return copy_face(solid.get(), spec["face"].cast<long>(), from_sheet);
}

BrepOwner sheet(const py::dict& spec, int depth)
{
    if (depth > 64) throw py::value_error("Too many nested extractions.");
    const auto kind = spec["kind"].cast<std::string>();
    if (kind == "Extract") return extract(spec, depth);
    if (kind == "Join") return edits::join(spec, depth);
    if (kind == "Split" || kind == "Trim") return edits::cut(spec, depth);
    if (kind != "Fill" && kind != "Extrude" && kind != "Revolve")
        throw py::value_error("Unknown surface type.");
    Point direction{}, origin{};
    double extent = 0;
    if (kind == "Extrude")
    {
        direction = unit(spec["direction"].cast<Point>());
        extent = dimension(spec["length"].cast<double>());
    }
    if (kind == "Revolve")
    {
        const auto axis = spec["axis"].cast<py::dict>();
        origin = position(axis["o"].cast<Point>());
        extent = dimension(spec["angle"].cast<double>(), 360.);
        direction = mul(unit(axis["d"].cast<Point>()), extent < 0. ? -1. : 1.);
        extent = std::abs(extent);
    }
    std::vector<Curve> owners;
    SmTArray<SmCurve*> curves;
    for (auto value : spec["curves"])
    {
        const auto profile = py::cast<py::dict>(value);
        const auto type = profile["kind"].cast<std::string>();
        if (type == "Spline") owners.push_back(spline(profile));
        else if (type == "Line")
        {
            const auto points = profile["points"].cast<std::array<Point, 2>>();
            const auto a = position(points[0]), b = position(points[1]);
            if (magnitude(sub(a, b)) < kDistanceTol) throw py::value_error("A profile line needs two distinct ends.");
            if (kind == "Extrude" && magnitude(cross(direction, unit(sub(a, b)))) < kAngleTol)
                throw py::value_error("A profile line is parallel to the extrusion.");
            if (kind == "Revolve")
            {
                const auto r0 = cross(direction, sub(a, origin));
                const auto r1 = cross(direction, sub(b, origin));
                if (magnitude(r0) < kDistanceTol && magnitude(r1) < kDistanceTol)
                    throw py::value_error("A line on the rotation axis cannot produce a surface.");
                if (dot(r0, r1) < 0. && magnitude(cross(r0, r1)) < kDistanceTol * magnitude(sub(r1, r0)))
                    throw py::value_error("The profile crosses the rotation axis. Split it at the axis.");
            }
            SmLine* raw = nullptr;
            check(SmApiCreateLineSegment(pt(a), pt(b), raw), "Profile line");
            owners.emplace_back(raw);
        }
        else if (type == "Circle" || type == "Arc")
        {
            const auto frame = read_frame(profile["frame"].cast<py::dict>());
            const double start = profile.contains("start") ? profile["start"].cast<double>() : 0.;
            const double span = type == "Circle" ? 360. : dimension(profile["end"].cast<double>() - start, 360.00000001);
            if (kind == "Extrude" && type == "Circle" && std::abs(dot(direction, frame.n())) < kAngleTol)
                throw py::value_error("The extrusion direction lies in the circle plane.");
            // Avoid the kernel's single-circle torus shortcut for a skew
            // rotation axis. Quarter arcs preserve the exact same profile.
            const bool skew = kind == "Revolve" && extent >= 359.99999 && type == "Circle"
                && (std::abs(dot(direction, frame.n())) > kAngleTol ||
                    std::abs(dot(sub(origin, frame.o), frame.n())) > kDistanceTol);
            const int pieces = skew ? 4 : 1;
            for (int i = 0; i < pieces; ++i)
                owners.push_back(circular(profile, start + span*i/pieces, span/pieces));
        }
        else throw py::value_error("Unsupported profile curve.");
    }
    if (owners.empty()) throw py::value_error("Select at least one profile curve.");
    for (const auto& curve : owners) curves.Add(curve.get());
    SmBrep* raw = nullptr;
    SmStatus status;
    if (kind == "Fill")
    {
        status = SmApiCreatePlanarFaces(curves, raw);
        // This API takes ownership on success. The sweep APIs make copies.
        if (status == SM_SUCCESS) for (auto& curve : owners) curve.release();
    }
    else if (kind == "Extrude")
        status = SmApiCreateLinearSweep(curves, vec(direction), extent, FALSE, raw);
    else status = SmApiCreateRotationalSweep(curves, pt(origin), vec(direction), extent, FALSE, raw);
    BrepOwner result(raw);
    check(status, kind == "Fill" ? "Fill requires closed planar contours" : "Surface sweep");
    if (!result || !result->GetNumFaces()) throw py::value_error("The surface has no faces.");
    return result;
}

py::dict surface3d(const py::dict& spec)
{
    py::dict result;
    const auto kind = spec["kind"].cast<std::string>();
    BrepOwner body;
    if (kind == "Split" || kind == "Trim")
    {
        auto pieces = edits::partition(spec, 0);
        result["regions"] = describe_regions(pieces);
        body = edits::retained(pieces, kind == "Trim");
    }
    else body = sheet(spec);
    SmTArray<SmFace*> faces;
    check(SmApiGetFaces(body.get(), faces), "Surface faces");
    SmTArray<SmEdge*> edges;
    const auto data = mesh(body.get(), &edges);
    if (!py::len(data["triangles"])) throw py::value_error("The surface has no displayable faces.");
    const auto metadata = face_metadata(body.get(), data);
    std::unordered_map<SmEdge*, double> lengths;
    for (auto* edge : edges)
    {
        double length;
        if (!edge->IsSeam() && SmApiEdgeComputeLength(edge, 1e-7, length) == SM_SUCCESS)
            lengths.emplace(edge, length);
    }
    // Only a direct extraction from one solid can supply source measurements.
    // Use the exported identity, never the position after stitching or import.
    const auto source_faces = spec.contains("source_faces") ? spec["source_faces"].cast<py::dict>() : py::dict();
    bool same_faces = !source_faces.empty() && source_faces.size() == faces.GetSize();
    if (same_faces)
    {
        std::set<ULONG> seen;
        for (auto* face : faces)
        {
            const auto role = face->GetUserIndex1();
            if (!role || !seen.insert(role).second || !source_faces.contains(py::int_(role-1)))
            {
                same_faces = false;
                break;
            }
        }
    }
    py::list descriptions;
    double area = 0.;
    for (ULONG i = 0; i < faces.GetSize(); ++i)
    {
        const auto meta = metadata[i].cast<py::dict>();
        const auto role = faces[i]->GetUserIndex1();
        py::dict source;
        if (same_faces) source = source_faces[py::int_(role-1)].cast<py::dict>();
        auto item = metrology::face_item(faces[i], meta, lengths, source);
        if (!item.contains("area"))
        {
            double value;
            check(SmApiFaceComputeArea(faces[i], 1e-7, value), "Surface area");
            item["area"] = value;
        }
        area += item["area"].cast<double>();
        if (meta["planar"].cast<bool>())
        {
            item["frame"] = meta["frame"];
            if (faces.GetSize() == 1) result["frame"] = meta["frame"];
        }
        descriptions.append(item);
    }
    if (!std::isfinite(area) || area <= kDistanceTol*kDistanceTol)
        throw py::value_error("The surface has zero or undefined area.");
    result["area"] = area;
    result["mesh"] = data;
    result["edges"] = data["edges"];
    py::list edge_items;
    for (auto* edge : edges)
    {
        if (edge->IsSeam() || !edge->GetCurve()) edge_items.append(py::none());
        else edge_items.append(metrology::edge_item(edge, py::none()));
    }
    result["edge_items"] = edge_items;
    result["faces"] = descriptions;
    return result;
}

py::dict surface_sample(const py::dict& spec, std::optional<UV> uv,
                        std::optional<Point> point, int index)
{
    if (bool(uv) == bool(point)) throw py::value_error("Specify either UV or a position on the face.");
    auto body = sheet(spec);
    SmTArray<SmFace*> faces;
    check(SmApiGetFaces(body.get(), faces), "Surface faces");
    if (index < 0 || static_cast<ULONG>(index) >= faces.GetSize())
        throw py::value_error("Missing surface face.");
    auto* face = faces[index];
    auto* surface = face->GetSurface();
    const auto domain = face->GetUVDomain();
    const auto lo = domain.GetMin(), hi = domain.GetMax();
    SmPoint2d parameter;
    SmPoint3d p;
    if (point)
    {
        double distance, gap;
        check(SmApiFaceClosestPoint(face, pt(position(*point)), p, distance), "Closest trimmed surface point");
        SmBoolean found = FALSE, multiple = FALSE;
        check(surface->DropPoint(p, domain, nullptr, found, parameter, gap, multiple), "Surface parameters");
        if (!found || gap > kDistanceTol) throw py::value_error("Cannot locate this point on the face.");
    }
    else
    {
        for (double t : *uv)
            if (!(t >= 0 && t <= 1)) throw py::value_error("U and V must be between 0 and 1.");
        parameter = SmPoint2d(lo.x + (*uv)[0]*(hi.x-lo.x), lo.y + (*uv)[1]*(hi.y-lo.y));
        check(surface->EvaluatePoint(parameter, p), "Surface position");
        SmPointClassification classification;
        check(face->Point3DClassify(p, SmZoneTol3d(kDistanceTol), TRUE, classification, &parameter), "Trim limits");
        if (classification.GetPointClass() == SM_PC_UNKNOWN)
            throw py::value_error("The requested point lies outside the trimmed face.");
    }
    SmVector3d normal;
    check(surface->EvaluateNormal(parameter, TRUE, TRUE, normal), "Surface normal");
    py::dict result;
    result["point"] = position(xyz(p));
    result["normal"] = unit(xyz(normal));
    result["uv"] = UV{(parameter.x-lo.x)/(hi.x-lo.x), (parameter.y-lo.y)/(hi.y-lo.y)};
    result["face"] = index;
    return result;
}
} // namespace sheets
