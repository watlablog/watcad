// Native selections borrow from a single build's owning bodies. Mesh
// sampling determines the pick index, never the measurement itself.
namespace metrology
{
bool finite(Point p) { return std::isfinite(dot(p,p)); }

py::dict edge_item(SmEdge* edge, const py::object& boundary)
{
    py::dict item;
    double length;
    if (SmApiEdgeComputeLength(edge, 1e-7, length) == SM_SUCCESS && std::isfinite(length))
        item["length"] = length;
    const auto samples = edge_samples(edge);
    if (edge->GetCurve()->IsLinear(kAngleTol))
    {
        item["kind"] = "line";
        item["points"] = std::array<Point, 2>{samples.front(), samples.back()};
        return item;
    }
    item["points"] = samples;
    item["kind"] = "curve";
    if (!boundary.is_none())
    {
        const auto ref = boundary.cast<py::dict>();
        if (ref.contains("radius"))
            for (const auto* key : {"kind", "center", "normal", "radius"}) item[key] = ref[key];
    }
    else
    {
        // Ambiguous face roles preclude a persistent reference, but still
        // allow an individual edge to be measured in this generation.
        SmAxis2Placement frame;
        double radius, start, end;
        if (edge->GetCurve()->IsArc(32, kDistanceTol, frame, radius, start, end))
        {
            item["kind"] = edge->IsClosed() ? "circle" : "arc";
            item["center"] = xyz(frame.GetOrigin());
            item["normal"] = xyz(frame.GetZAxis());
            item["radius"] = radius;
        }
    }
    SmVector3d a, b;
    const auto domain = edge->GetInterval();
    if (!edge->IsClosed() && SmApiEdgeTangent(edge, domain.GetMin(), a) == SM_SUCCESS
        && SmApiEdgeTangent(edge, domain.GetMax(), b) == SM_SUCCESS)
        item["tangents"] = std::array<Point, 2>{xyz(a), xyz(b)};
    return item;
}

// Recognize canonical surfaces even after conversion to NURBS. A circular
// boundary alone is not sufficient evidence of a cylinder.
template<class T, class Recognize>
const T* canonical(SmSurface* surface, std::unique_ptr<T>& owner, Recognize recognize)
{
    if (auto* analytic = dynamic_cast<T*>(surface)) return analytic;
    if (auto* spline = dynamic_cast<SmBSplineSurface*>(surface))
    {
        T* raw = nullptr;
        const bool ok = recognize(*surface->GetContext(), spline, raw, 1.0);
        owner.reset(raw);
        if (ok) return raw;
    }
    return nullptr;
}

void curved_face(SmSurface* surface, py::dict& item)
{
    std::unique_ptr<SmCylinder> cylinder;
    std::unique_ptr<SmSphere> sphere;
    std::unique_ptr<SmTorus> torus;
    SmAxis2Placement frame;
    double radius, major;
    item["kind"] = "surface";
    if (const auto* c = canonical(surface, cylinder, SmCylinder::IsNurbSurfaceCylinder))
    {
        if (c->GetCanonical(frame, radius) != SM_SUCCESS) return;
        item["kind"] = "cylinder";
        const auto axis = xyz(frame.GetZAxis());
        auto center = xyz(frame.GetOrigin());
        if (item.contains("centroid"))
            center = add(center, mul(axis, dot(sub(item["centroid"].cast<Point>(), center), axis)));
        item["axis"] = axis;
        item["center"] = center;
    }
    else if (const auto* s = canonical(surface, sphere, SmSphere::IsNurbSurfaceSphere))
    {
        if (s->GetCanonical(frame, radius) != SM_SUCCESS) return;
        item["kind"] = "sphere";
        item["center"] = xyz(frame.GetOrigin());
    }
    else if (const auto* t = canonical(surface, torus, SmTorus::IsNurbSurfaceTorus))
    {
        if (t->GetCanonical(frame, major, radius) != SM_SUCCESS) return;
        item["kind"] = "torus";
        item["major_radius"] = major;
        item["center"] = xyz(frame.GetOrigin());
        item["axis"] = xyz(frame.GetZAxis());
    }
    else return;
    item["radius"] = radius;
}

py::dict face_item(SmFace* face, const py::dict& metadata,
                   const std::unordered_map<SmEdge*, double>& lengths,
                   const py::dict& source = py::dict())
{
    py::dict item;
    SmTArray<SmEdge*> boundary;
    face->GetEdges(boundary);
    double perimeter = 0.;
    bool complete = true;
    for (auto* edge : boundary)
    {
        if (edge->IsSeam()) continue;
        const auto it = lengths.find(edge);
        if (it == lengths.end()) { complete = false; break; }
        perimeter += it->second;
    }
    if (complete) item["perimeter"] = perimeter;

    // Integration of trimmed cylindrical faces can dominate the whole
    // preview. Reuse the confirmed integral only on an unchanged boundary.
    double area;
    SmPoint3d centroid;
    if (complete && source.contains("centroid") && source.contains("area") && source.contains("perimeter")
        && std::abs(perimeter - source["perimeter"].cast<double>()) <= 1.e-8
        && metadata["planar"].cast<bool>() == (source["kind"].cast<std::string>() == "plane"))
    {
        item["area"] = source["area"].cast<double>();
        item["centroid"] = source["centroid"].cast<Point>();
    }
    else if (SmApiFaceComputeCentroid(face, 1e-7, area, centroid) == SM_SUCCESS
             && std::isfinite(area) && finite(xyz(centroid)))
    {
        item["area"] = area;
        item["centroid"] = xyz(centroid);
    }
    if (metadata["planar"].cast<bool>())
    {
        item["kind"] = "plane";
        const auto frame = read_frame(metadata["frame"].cast<py::dict>());
        item["normal"] = frame.n();
        item["origin"] = frame.o;
    }
    else curved_face(face->GetSurface(), item);
    return item;
}

struct Topology
{
    SmTArray<SmFace*> faces;
    SmTArray<SmEdge*> edges;

    py::dict describe(SmBrep* solid, const SmTArray<SmEdge*>& ordered, const py::dict& data)
    {
        check(SmApiGetFaces(solid, faces), "SmApiGetFaces");
        edges.Append(ordered);
        py::list edge_items, face_items;
        const auto boundaries = data["boundary_refs"].cast<py::list>();
        std::unordered_map<SmEdge*, double> lengths;
        for (ULONG i = 0; i < edges.GetSize(); ++i)
        {
            try
            {
                auto item = edge_item(edges[i], boundaries[i]);
                if (item.contains("length")) lengths.emplace(edges[i], item["length"].cast<double>());
                edge_items.append(item);
            }
            catch (const std::runtime_error&)
            {
                // An unsampleable seam must not prevent ordinary modeling.
                edge_items.append(py::dict());
            }
        }
        const auto metadata = data["faces"].cast<py::list>();
        for (ULONG i = 0; i < faces.GetSize(); ++i)
            face_items.append(face_item(faces[i], metadata[i].cast<py::dict>(), lengths));
        py::dict result;
        result["edge"] = edge_items;
        result["face"] = face_items;
        return result;
    }
};

using Closest = std::array<Point, 2>;

struct Target
{
    SmFace* face = nullptr;
    SmEdge* edge = nullptr;

    std::unique_ptr<SmShape> shape() const
    {
        // The individual shape automatically includes the vertices of its
        // edges and all boundary loops of its face, including interior loops.
        SmTArray<SmBrep*> breps;
        SmTArray<SmFace*> faces;
        SmTArray<SmEdge*> edges;
        SmTArray<SmVertex*> vertices;
        if (face) faces.Add(face);
        if (edge) edges.Add(edge);
        const auto* context = face ? face->GetContext() : edge->GetContext();
        return std::unique_ptr<SmShape>(new (*context) SmShape(breps, faces, edges, vertices));
    }

    Point closest(Point query) const
    {
        SmPoint3d result;
        double distance, t;
        if (face)
            check(SmApiFaceClosestPoint(face, pt(query), result, distance), "Closest trimmed face point");
        else
        {
            check(SmApiEdgeClosestPoint(edge, pt(query), result, t, distance), "Closest edge point");
            int classification;
            check(SmApiEdgeClassifyParameter(edge, t, classification), "Classify edge parameter");
            if (classification != SM_PC_EDGE && classification != SM_PC_VERTEX)
                throw std::runtime_error("Outside edge interval.");
        }
        return xyz(result);
    }

    // Project the bounding sphere onto an unbounded support. Its diameter
    // bounds all possible closest points, independently of global position.
    std::pair<Point,double> bounds() const
    {
        SmPoint3d lo, hi;
        check(face ? SmApiFaceBoundingBox(face, FALSE, lo, hi)
                   : SmApiEdgeBoundingBox(edge, FALSE, lo, hi), "Measurement bounds");
        const auto diagonal = sub(xyz(hi), xyz(lo));
        return {mul(add(xyz(lo), xyz(hi)), .5), std::sqrt(dot(diagonal, diagonal)) + 1.};
    }

    bool contains(Point p) const
    {
        if (!finite(p)) return false;
        const auto delta = sub(closest(p), p);
        return dot(delta,delta) <= kDistanceTol * kDistanceTol;
    }
};

Target select(const std::map<long, Topology>& topology, const py::dict& input)
{
    const auto& body = topology.at(input["body"].cast<long>());
    const auto index = input["index"].cast<ULONG>();
    const auto kind = input["kind"].cast<std::string>();
    if (kind == "face" && index < body.faces.GetSize()) return {body.faces[index], nullptr};
    if (kind == "edge" && index < body.edges.GetSize()) return {nullptr, body.edges[index]};
    throw std::runtime_error("Missing measurement target.");
}

Point read_point(const py::dict& input, const char* field)
{
    auto p = input[field].cast<Point>();
    if (!finite(p)) throw std::runtime_error("Invalid measurement coordinates.");
    return p;
}

Closest two_targets(const Target& first, const Target& second)
{
    auto a = first.shape(), b = second.shape();
    SmSolutionArray solutions;
    check(SmTopologySolver::ShapeShapeSolve(a.get(), b.get(), SM_SO_MINIMIZE, SM_SR_SINGLE,
          1e-7, SM_BIG_DOUBLE, nullptr, solutions), "Minimum distance");
    SmPoint3d p, q;
    if (solutions.GetSize() && solutions[0].GetPoint(0, p) == SM_SUCCESS
        && solutions[0].GetPoint(1, q) == SM_SUCCESS
        && first.contains(xyz(p)) && second.contains(xyz(q)))
        return {xyz(p), xyz(q)};
    throw std::runtime_error("No verified minimum on these trims.");
}

Closest to_plane(const Target& target, const py::dict& input)
{
    const auto [mid, half] = target.bounds();
    const auto n = unit(read_point(input, "direction"));
    const auto p = sub(mid, mul(n, dot(sub(mid, read_point(input, "origin")), n)));
    const auto frame = plane_frame(p, n);
    SmBrep* raw = nullptr;
    check(SmApiCreatePlane(SmVector3d(-half,-half,0), 2*half, 2*half, raw), "Plane patch");
    BrepOwner plane(raw);
    check(SmApiTransform(raw, SmAxis2Placement(pt(p), vec(frame.u), vec(frame.v))), "Plane placement");
    SmTArray<SmFace*> faces;
    check(SmApiGetFaces(raw, faces), "Plane face");
    if (faces.GetSize() != 1) throw std::runtime_error("Missing plane face.");
    return two_targets(target, {faces[0], nullptr});
}

std::unique_ptr<SmCurve> comparison_curve(const Target& target, const py::dict& input)
{
    const auto kind = input["kind"].cast<std::string>();
    if (kind == "circle" || kind == "arc")
    {
        const auto center = read_point(input, "center");
        const auto n = unit(read_point(input, "normal"));
        const auto radius = input["radius"].cast<double>();
        if (!std::isfinite(radius) || radius <= 0) throw std::runtime_error("Invalid radius.");
        SmBSplineCurve* raw = nullptr;
        auto frame = plane_frame(center,n);
        if (kind == "circle")
            check(SmApiCreateCircle(SmPoint3d(0,0,0), radius, raw), "Sketch circle");
        else
        {
            const auto points = input["points"].cast<EdgeSamples>();
            frame.u = unit(sub(points[0],center));
            frame.v = unit(cross(n,frame.u));
            const auto angle = [&](Point p) {
                auto r = unit(sub(p,center));
                const auto a = std::atan2(dot(r,frame.v), dot(r,frame.u));
                return a < 0 ? a + 2*kPi : a;
            };
            if (angle(points[1]) > angle(points[2])) frame.v = mul(frame.v,-1);
            check(SmApiCreateArc(SmPoint3d(0,0,0), radius, 0, angle(points[2])*180/kPi, raw), "Sketch arc");
        }
        std::unique_ptr<SmCurve> owner(raw);
        check(SmApiTransform(raw, SmAxis2Placement(pt(center), vec(frame.u), vec(frame.v))), "Curve placement");
        return owner;
    }
    Closest ends;
    if (kind == "line")
        ends = input["points"].cast<Closest>();
    else if (kind == "axis" || kind == "ray")
    {
        const auto [mid, half] = target.bounds();
        const auto d = unit(read_point(input, "direction"));
        const auto p = read_point(input, "origin");
        const double t = dot(sub(mid,p), d);
        if (kind == "ray")
            ends = {p, add(p, mul(d, std::max(1.,t+half)))};
        else
            ends = {add(p,mul(d,t-half)), add(p,mul(d,t+half))};
    }
    else throw std::runtime_error("Unsupported measurement mode.");
    if (!finite(ends[0]) || !finite(ends[1])) throw std::runtime_error("Invalid line.");
    SmLine* raw = nullptr;
    check(SmApiCreateLineSegment(pt(ends[0]), pt(ends[1]), raw), "Measurement line");
    return std::unique_ptr<SmCurve>(raw);
}

Closest to_curve(const Target& target, const py::dict& input)
{
    auto shape = target.shape();
    const auto curve = comparison_curve(target, input);
    SmSolutionArray solutions;
    check(SmTopologySolver::ShapeCurveSolve(shape.get(), *curve, curve->GetNaturalInterval(),
          SM_SO_MINIMIZE, SM_SR_SINGLE, 1e-7, SM_BIG_DOUBLE, nullptr, solutions), "Minimum curve distance");
    SmPoint3d a, b;
    if (solutions.GetSize() && solutions[0].GetPoint(curve.get(), FALSE, a) == SM_SUCCESS
        && solutions[0].GetPoint(curve.get(), TRUE, b) == SM_SUCCESS
        && target.contains(xyz(a)) && finite(xyz(b))) return {xyz(a), xyz(b)};
    throw std::runtime_error("No verified curve distance.");
}

py::list solve_pairs(const std::map<long, Topology>& topology, const py::object& requests)
{
    py::list results;
    for (auto value : requests)
    {
        try
        {
            auto inputs = py::cast<std::array<py::dict,2>>(value);
            const auto is_topology = [](const py::dict& d) {
                const auto kind = d["kind"].cast<std::string>();
                return kind == "face" || kind == "edge";
            };
            const bool reverse = !is_topology(inputs[0]);
            if (reverse) std::swap(inputs[0], inputs[1]);
            auto target = select(topology, inputs[0]);
            const auto& other = inputs[1];
            const auto kind = other["kind"].cast<std::string>();
            Closest pair;
            if (kind == "point")
            {
                pair[1] = read_point(other,"point");
                pair[0] = target.closest(pair[1]);
            }
            else if (kind == "plane")
                pair = to_plane(target, other);
            else if (is_topology(other))
                pair = two_targets(target, select(topology, other));
            else
                pair = to_curve(target, other);
            if (!finite(pair[0]) || !finite(pair[1])) throw std::runtime_error("Nonfinite measurement.");
            if (reverse) std::swap(pair[0], pair[1]);
            results.append(py::cast(pair));
        }
        catch (const std::exception&)
        {
            // A missing reference or a numerical failure is local to this
            // measurement. Keep other results and the confirmed solid intact.
            results.append(py::none());
        }
    }
    return results;
}
} // namespace metrology
