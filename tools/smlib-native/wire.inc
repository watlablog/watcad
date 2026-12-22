// Exact wireframe results are borrowed by consumers during a single replay.
// Only sampled display paths and measurements outlive that replay.
namespace sheets
{
py::dict describe(Curve curve)
{
    py::dict result;
    if (!curve) throw py::value_error("Empty curve result.");
    const auto span = curve->GetNaturalInterval();
    const bool line = curve->IsLinear(kAngleTol);
    const int count = line ? 1 : 192;
    std::vector<Point> path;
    for (int i = 0; i <= count; ++i)
    {
        SmPoint3d p;
        check(curve->EvaluatePoint(span.Evaluate(double(i)/count), p), "Curve evaluation");
        path.push_back(position(xyz(p)));
    }
    result["points"] = path;
    if (line)
    {
        result["kind"] = "Line";
        return result;
    }
    result["length"] = length(*curve);
    SmAxis2Placement frame;
    double radius, first, last;
    // Only promote truly circular segments. Fitting a nearly circular
    // projected spline shifts its end points enough to miss a cylinder seam.
    if (curve->IsArc(32, 1e-8, frame, radius, first, last))
    {
        result["kind"] = "Arc";
        result["center"] = xyz(frame.GetOrigin());
        result["normal"] = xyz(frame.GetZAxis());
        result["radius"] = radius;
        return result;
    }
    result["kind"] = "Spline";
    result["resolved"] = py::cast(ResolvedCurve{std::move(curve)});
    return result;
}

py::list describe_all(SmTArray<SmCurve*>& curves)
{
    std::vector<Curve> owners;
    for (auto* c : curves) owners.emplace_back(c);
    py::list results;
    for (auto& c : owners) results.append(describe(std::move(c)));
    return results;
}

Curve edge_segment(SmEdge* edge)
{
    if (!edge || !edge->GetCurve()) throw py::value_error("No usable boundary curve.");
    auto copy = copy_curve(*edge->GetCurve());
    auto range = edge->GetInterval();
    const auto full = copy->GetNaturalInterval();
    if (range.GetMin() != full.GetMin() || range.GetMax() != full.GetMax())
        check(copy->Trim(range), "Trim boundary curve");
    return copy;
}

BrepOwner support_brep(const py::dict& spec)
{
    if (spec["kind"].cast<std::string>() == "Solid")
        return import_solid(1, spec["solid"].cast<std::string>());
    return sheet(spec);
}

py::list boundaries(const py::dict& spec)
{
    auto body = support_brep(spec);
    SmTArray<SmFace*> faces;
    check(SmApiGetFaces(body.get(), faces), "Boundary faces");
    SmTArray<SmEdge*> ordered;
    SmTArray<SmPoint3d> samples;
    SmTArray<ULONG> counts;
    check(SmApiTessellateBoundaries(body.get(), 5, samples, counts, ordered), "Boundary edge order");
    std::unordered_map<SmFace*, ULONG> face_ids;
    const bool solid = spec["kind"].cast<std::string>() == "Solid";
    for (ULONG i = 0; i < faces.GetSize(); ++i)
        face_ids[faces[i]] = solid ? faces[i]->GetUserIndex1()-1 : i;
    std::unordered_map<SmEdge*, ULONG> ids;
    for (ULONG i = 0; i < ordered.GetSize(); ++i) ids[ordered[i]] = i;
    py::list results;
    for (auto* face : faces)
    {
        SmTArray<ULONG> sizes;
        SmTArray<SmEdge*> edges;
        SmTArray<SmOrientType> directions;
        check(SmApiFaceGetBoundaryLoops(face, sizes, edges, directions), "Boundary loops");
        ULONG offset = 0;
        for (ULONG j = 0; j < sizes.GetSize(); ++j)
        {
            for (ULONG k = 0; k < sizes[j]; ++k, ++offset)
            {
                auto* edge = edges[offset];
                if (edge->IsSeam() || !edge->GetCurve()) continue;
                py::dict item;
                item["face"] = face_ids.at(face);
                item["loop"] = j;
                item["edge"] = ids.at(edge);
                item["opposite"] = directions[offset] == SM_OT_OPPOSITE;
                item["tangent"] = bool(edge->IsTangentEdge(1e-4));
                SmTArray<SmFace*> adjacent;
                edge->GetFaces(adjacent);
                std::vector<ULONG> incident;
                for (auto* f : adjacent) incident.push_back(face_ids.at(f));
                std::sort(incident.begin(), incident.end());
                item["adjacent"] = incident;
                item["curve"] = describe(edge_segment(edge));
                results.append(item);
            }
        }
    }
    return results;
}

py::dict curve_piece(const py::dict& spec, const std::optional<Point>& start,
                     const std::optional<Point>& end, bool reverse)
{
    auto curve = profile_curve(spec);
    const auto full = curve->GetNaturalInterval();
    auto parameter = [&](Point p) {
        double t, gap;
        SmPoint3d q;
        check(SmApiCurveClosestPoint(curve.get(), pt(position(p)), q, t, gap), "Split parameter");
        if (gap > 1e-5) throw py::value_error("The split point is not on the curve.");
        return t;
    };
    if (start || end)
    {
        const double a = start ? parameter(*start) : full.GetMin();
        const double b = end ? parameter(*end) : full.GetMax();
        if (!(a < b)) throw py::value_error("Invalid curve trim limits.");
        SmExtent1d interval(a, b);
        check(curve->Trim(interval), "Trim curve");
    }
    if (reverse)
    {
        SmExtent1d reversed;
        check(curve->ReverseParameterization(curve->GetNaturalInterval(), reversed), "Reverse curve");
    }
    return describe(std::move(curve));
}

py::list intersect_shapes(const py::dict& a, const py::dict& b)
{
    // Curves precede surfaces/solids, and planes come last.
    auto is_curve = [](const std::string& k) {
        return k == "Line" || k == "Arc" || k == "Circle" || k == "Spline";
    };
    const auto ak = a["kind"].cast<std::string>(), bk = b["kind"].cast<std::string>();
    SmTArray<SmCurve*> curves;
    SmTArray<SmPoint3d> points;
    BrepOwner owner;
    if (is_curve(ak))
    {
        auto first = profile_curve(a);
        if (is_curve(bk))
        {
            auto second = profile_curve(b);
            SmTArray<double> t, s;
            check(SmApiIntersectCurves(first.get(), second.get(), &points, &t, &s), "No curve intersection");
            for (ULONG i = 0; i < points.GetSize(); ++i)
            {
                SmPoint3d p, q;
                check(first->EvaluatePoint(t[i], p), "Intersection on first curve");
                check(second->EvaluatePoint(s[i], q), "Intersection on second curve");
                if (magnitude(sub(xyz(p),xyz(q))) > 1e-5)
                    throw py::value_error("The curves do not meet within tolerance.");
            }
        }
        else
        {
            BrepOwner target;
            if (bk == "Plane")
            {
                const auto frame = read_frame(b["frame"].cast<py::dict>());
                const double half = dimension(b["half"].cast<double>());
                SmBrep* raw = nullptr;
                check(SmApiCreatePlane(SmVector3d(-half,-half,0),2*half,2*half,raw),"Section plane");
                target.reset(raw);
                check(SmApiTransform(raw, SmAxis2Placement(pt(frame.o), vec(frame.u), vec(frame.v))),
                      "Section plane placement");
            }
            else target = support_brep(b);
            check(SmApiIntersectCurveBrep(first.get(), target.get(), curves, points), "No intersection on support");
            if (curves.GetSize())
            {
                for (auto* curve : curves) delete curve;
                throw py::value_error("The curve overlaps the support. Choose a transverse intersection.");
            }
        }
    }
    else
    {
        owner = support_brep(a);
        auto& first = owner;
        if (bk == "Plane")
        {
            auto frame = read_frame(b["frame"].cast<py::dict>());
            check(SmApiIntersectBrepWithPlane(first.get(), vec(frame.o), vec(unit(frame.n())), curves),
                  "No section with plane");
        }
        else
        {
            auto second = support_brep(b);
            check(SmApiIntersectBreps(first.get(), second.get(), curves, &points), "Intersect surfaces");
        }
    }
    auto result = describe_all(curves);
    // Associate section segments with the generating faces, including
    // independent hole walls. Loop numbering can change on an SMB roundtrip.
    if (ak == "Solid")
    {
        SmTArray<SmFace*> faces;
        check(SmApiGetFaces(owner.get(), faces), "Section supports");
        for (auto item : result)
        {
            auto record = item.cast<py::dict>();
            const auto path = record["points"].cast<std::vector<Point>>();
            const auto mid = path.size()==2 ? mul(add(path[0],path[1]), .5) : path[path.size()/2];
            std::vector<ULONG> support;
            for (auto* face : faces)
            {
                SmPoint3d close;
                double gap;
                if (SmApiFaceClosestPoint(face,pt(mid),close,gap)==SM_SUCCESS && gap < 1.e-5)
                    support.push_back(face->GetUserIndex1()-1);
            }
            record["supports"] = support;
        }
    }
    for (auto point : points)
    {
        py::dict item;
        item["kind"] = "Point";
        item["point"] = position(xyz(point));
        result.append(item);
    }
    return result;
}

py::list project_wire(const py::dict& spec, const py::dict& support, const std::optional<Point>& direction)
{
    auto curve = profile_curve(spec);
    SmTArray<SmCurve*> result;
    if (support["kind"].cast<std::string>() == "Plane")
    {
        const auto frame = read_frame(support["frame"].cast<py::dict>());
        const auto normal = unit(frame.n());
        const auto d = direction ? unit(position(*direction)) : normal;
        if (std::abs(dot(normal,d)) < kAngleTol)
            throw py::value_error("The direction is parallel to the projection plane.");
        SmCurve* raw = nullptr;
        check(curve->CreatePlaneProjection(*SmApiGetOrCreateContext(), SM_PT_PARALLEL, pt(frame.o),
                                           vec(normal),vec(d),raw), "Projection onto plane");
        result.Add(raw);
        return describe_all(result);
    }
    auto body = support_brep(support);
    auto* bs = curve->GetRootCurve();
    if (!bs) throw py::value_error("Select a NURBS-compatible profile.");
    if (direction)
    {
        // The API wrapper's implicit 0.001 mm approximation can leave a
        // projected edge too far from its own support for an exact split.
        const SmApproxTol3d tolerance = kDistanceTol / 10.;
        check(body->CreateParallelProjectionCurves(*SmApiGetOrCreateContext(), *bs,
              vec(unit(position(*direction))), nullptr, &tolerance, nullptr,
              &result, nullptr, nullptr), "Directional projection");
        if (!result.GetSize()) throw py::value_error("The projection misses the support.");
    }
    else
    {
        SmTArray<SmFace*> faces;
        check(SmApiGetFaces(body.get(), faces), "Support faces");
        if (faces.GetSize() != 1) throw py::value_error("Choose one patch for normal projection.");
        SmTArray<SmBSplineCurve*> projected;
        check(SmApiProjectCurve(bs, faces[0]->GetSurface(), nullptr, &projected), "Normal projection");
        for (auto* p : projected) result.Add(p);
        for (auto* c : result)
        {
            for (int i=0; i<=32; ++i)
            {
                SmPoint3d p, q;
                double gap;
                check(c->EvaluatePoint(c->GetNaturalInterval().Evaluate(i/32.), p), "Projected trim check");
                if (SmApiFaceClosestPoint(faces[0],p,q,gap) != SM_SUCCESS || gap > 1e-5)
                {
                    for (auto* ptr : result) delete ptr;
                    throw py::value_error("Projection crosses the trim of the support. Use a direction.");
                }
            }
        }
    }
    return describe_all(result);
}
} // namespace sheets
