// Included by sheets.inc. Cut fresh BReps so even a partially successful
// kernel operation can never change an upstream face or a previewed solid.
namespace edits
{
bool flag(const py::dict& spec, const char* key, bool fallback = false)
{
    return spec.contains(key) ? spec[key].cast<bool>() : fallback;
}

using Faces = std::vector<SmFace*>;
using Cuts = std::set<SmEdge*>;

// Faces on opposite sides of an imprint share an edge, but are separate
// selectable regions. Existing joints and periodic seams remain connected.
std::vector<Faces> islands(SmBrep* brep, const Cuts& cuts, bool tangent = false)
{
    SmTArray<SmFace*> faces;
    SmTArray<SmEdge*> edges;
    check(SmApiGetFaces(brep, faces), "Reading sheet faces");
    check(SmApiGetEdges(brep, edges), "Reading sheet edges");
    std::unordered_map<SmFace*, Faces> adjacency;
    for (auto* edge : edges)
    {
        if (cuts.count(edge)) continue;
        SmTArray<SmFace*> adjacent;
        edge->GetFaces(adjacent);
        if (edge->IsSpine() || adjacent.GetSize() > 2)
            throw py::value_error("Non-manifold surface. More than two faces meet at one edge.");
        if (adjacent.GetSize() == 2 && adjacent[0] != adjacent[1])
        {
            if (tangent && !edge->IsTangentEdge(1e-4))
                throw py::value_error("Join: adjoining faces are not tangent.");
            adjacency[adjacent[0]].push_back(adjacent[1]);
            adjacency[adjacent[1]].push_back(adjacent[0]);
        }
    }
    std::set<SmFace*> visited;
    std::vector<Faces> result;
    for (auto* face : faces)
    {
        if (!visited.insert(face).second) continue;
        auto& region = result.emplace_back();
        region.push_back(face);
        for (size_t i = 0; i < region.size(); ++i)
            for (auto* next : adjacency[region[i]])
                if (visited.insert(next).second) region.push_back(next);
    }
    return result;
}

BrepOwner stitch(std::vector<BrepOwner> pieces, double tolerance, bool connected, bool tangent)
{
    if (pieces.empty()) throw py::value_error("Select at least one surface region.");
    if (!std::isfinite(tolerance) || tolerance <= 0.)
        throw py::value_error("Merging distance must be positive.");
    auto body = std::move(pieces.front());
    if (pieces.size() > 1)
    {
        for (size_t i = 1; i < pieces.size(); ++i)
            check(body->MergeBrep(*pieces[i]), "Collecting surfaces");
        // Do not squeeze short edges, bridge gaps beyond tolerance or remove slivers.
        ULONG stitched = 0, open = 0;
        double vertex_gap = 0., edge_gap = 0.;
        check(SmApiStitchAdvanced(body.get(), tolerance, FALSE, TRUE, TRUE, FALSE,
                                  stitched, open, vertex_gap, edge_gap), "Joining surfaces");
        if (std::max(vertex_gap, edge_gap) > tolerance + kDistanceTol)
            throw py::value_error("The gap exceeds the specified merging distance.");
        // The stitcher's acceptance tolerance can be larger than the
        // original vertices' tolerances. Refresh those values only, never
        // remove slivers or heal unrelated features.
        if (std::max(vertex_gap, edge_gap) > kDistanceTol)
            check(body->HealBrep(SM_HO_FIX_TOLSIZES), "Updating joined edge and vertex tolerances");
    }
    const auto count = islands(body.get(), {}, tangent).size();
    if (!count || (connected && count != 1))
        throw py::value_error("Join: " + std::to_string(count) + " separate regions. "
                              "Select adjoining surfaces or disable Check connectivity.");
    SmAssertArray failures;
    if (!body->AssertValid(&failures, SM_LEVEL_2, SM_WALK))
        throw py::value_error("Joining these surfaces would create invalid geometry.");
    return body;
}

BrepOwner join(const py::dict& spec, int depth)
{
    std::vector<BrepOwner> pieces;
    // Preserve the original copy and stitch order (including edge indices)
    // while importing a shared source solid only once for a run of faces.
    py::object payload;
    BrepOwner solid;
    for (auto item : spec["surfaces"])
    {
        auto part = py::cast<py::dict>(item);
        if (part["kind"].cast<std::string>() == "Extract" && part.contains("solid") && !part.contains("source"))
        {
            if (depth >= 64) throw py::value_error("Too many nested extractions.");
            if (!solid || payload.ptr() != part["solid"].ptr())
            {
                payload = part["solid"];
                solid = import_solid(1, payload.cast<std::string>());
            }
            pieces.push_back(copy_face(solid.get(), part["face"].cast<long>(), false));
        }
        else pieces.push_back(sheet(part, depth + 1));
    }
    return stitch(std::move(pieces), spec.contains("tolerance") ? spec["tolerance"].cast<double>() : .001,
                  flag(spec, "connectivity", true), flag(spec, "tangency"));
}

// Give an infinite cutting plane a finite extent strictly beyond the target.
BrepOwner plane_tool(SmBrep* body, const Frame& frame)
{
    SmPoint3d lo, hi;
    check(SmApiBrepBoundingBox(body, FALSE, lo, hi), "Sheet bounds");
    const auto normal = unit(frame.n());
    const auto center = mul(add(xyz(lo), xyz(hi)), .5);
    const auto span = magnitude(sub(xyz(hi), xyz(lo))) + 1.;
    const auto height = dot(sub(center, position(frame.o)), normal);
    if (std::abs(height) > span) throw py::value_error("The plane misses the surface.");
    const Frame patch{sub(center, mul(normal, height)), unit(frame.u), unit(cross(normal, frame.u))};
    const std::array<Point, 4> corners{
        world(patch,-span,-span), world(patch,span,-span), world(patch,span,span), world(patch,-span,span)};
    std::array<Curve, 4> owners;
    SmTArray<SmCurve*> curves;
    for (int i = 0; i < 4; ++i)
    {
        SmLine* line = nullptr;
        check(SmApiCreateLineSegment(pt(corners[i]), pt(corners[(i+1)%4]), line), "Cutting plane edge");
        owners[i].reset(line);
        curves.Add(line);
    }
    SmBrep* raw = nullptr;
    check(SmApiCreatePlanarFaces(curves, raw), "Cutting plane");
    for (auto& owner : owners) owner.release();
    return BrepOwner(raw);
}

Cuts imprint(SmBrep* target, BrepOwner cutter)
{
    SmTArray<SmEdge*> edges;
    SmBrep* result = nullptr;
    const auto status = SmApiBooleanWithCurves(target, cutter.get(), SM_BO_IMPRINT, result, edges);
    if (status == SM_SUCCESS) cutter.release();
    check(status, "Cutting surface");
    if (result != target) throw std::runtime_error("Unexpected imprint ownership.");
    Cuts cuts;
    for (auto* edge : edges) cuts.insert(edge);
    return cuts;
}

// A projection already describes the chosen side of the support. Projecting
// again here could also cut through the far wall of the cylinder.
Cuts imprint_curves(SmBrep* target, const py::dict& cutter)
{
    SmTArray<SmFace*> faces;
    check(SmApiGetFaces(target, faces), "Surface to split");
    std::map<SmFace*, SmTArray<SmCurve*>> on_face;
    std::vector<Curve> curves;
    for (auto item : cutter["curves"])
    {
        auto curve = profile_curve(py::cast<py::dict>(item));
        const auto domain = curve->GetNaturalInterval();
        SmFace* found = nullptr;
        for (auto* face : faces)
        {
            bool on = true;
            for (int i = 0; i <= 8 && on; ++i)
            {
                SmPoint3d p, q;
                double gap;
                check(curve->EvaluatePoint(domain.Evaluate(i/8.), p), "Cutting curve");
                SmTArray<SmPoint2d> uv;
                const auto status = SmApiSurfaceClosestPoint(face->GetSurface(), p, q, uv, gap);
                on = status == SM_SUCCESS && gap <= 5*kDistanceTol;
            }
            if (on)
            {
                on_face[face].Add(curve.get());
                found = face;
            }
        }
        if (!found) throw py::value_error("The cutting curve must lie on the surface. Use Projection first.");
        curves.push_back(std::move(curve));
    }
    Cuts cuts;
    const auto editing = target->m_bEditingEnabled;
    target->m_bEditingEnabled = TRUE;
    for (auto* face : faces)
    {
        if (!on_face.count(face)) continue;
        SmTArray<SmFace*> new_faces;
        SmTArray<SmEdge*> edges;
        check(target->MergeCurvesOnSurface(*face->GetSurface(), 5*kDistanceTol, on_face.at(face),
                                          nullptr, new_faces, edges, TRUE), "Splitting along curves");
        for (auto* edge : edges) cuts.insert(edge);
    }
    target->m_bEditingEnabled = editing;
    return cuts;
}

struct Region
{
    BrepOwner body;
    int source;
    double area;
    Point center, inside;
    bool selected = false;
};

using Regions = std::vector<Region>;

void collect(Regions& regions, BrepOwner body, const Cuts& cuts, size_t before, int side,
             const std::optional<Frame>& plane, bool other, bool both)
{
    auto groups = islands(body.get(), cuts);
    if (cuts.empty() || groups.size() <= before)
        throw py::value_error("The cutting element does not divide the surface. Check its limits.");
    const size_t start = regions.size();
    for (const auto& group : groups)
    {
        Region region{BrepOwner(new (*body->GetContext()) SmBrep()), side, 0., {}, {}};
        SmTArray<SmFace*> selected;
        for (auto* face : group)
        {
            SmPoint3d centroid;
            double area;
            check(SmApiFaceComputeCentroid(face, 1e-7, area, centroid), "Surface region area");
            region.area += area;
            region.center = add(region.center, mul(xyz(centroid), area));
            selected.Add(face);
        }
        if (!std::isfinite(region.area) || region.area <= kDistanceTol*kDistanceTol)
            throw py::value_error("A zero-area region was found at the cut.");
        region.center = mul(region.center, 1./region.area);
        SmPoint3d inside;
        check(SmApiFaceInternalPoint(group.front(), inside), "Finding an interior point");
        region.inside = xyz(inside);
        check(body->CopyFaces(selected, region.body.get(), nullptr, FALSE), "Copying a surface region");
        regions.push_back(std::move(region));
    }
    // A plane's oriented normal defines the first side. For other tools,
    // prefer the main sheet (e.g. the wall outside a closed opening).
    auto first = regions.begin() + start;
    std::sort(first, regions.end(), [](const Region& a, const Region& b) {
        return a.area != b.area ? a.area > b.area : a.center < b.center;
    });
    for (auto it = first; it != regions.end(); ++it)
    {
        const bool positive = plane ? dot(plane->n(), sub(it->inside, plane->o)) > 0. : it == first;
        it->selected = both || (positive != other);
    }
}

std::vector<size_t> picked(const py::dict& spec, const char* field, const Regions& regions)
{
    std::vector<size_t> result;
    if (!spec.contains(field)) return result;
    for (auto item : spec[field])
    {
        const auto p = pt(position(py::cast<Point>(item)));
        double best = 1e100, next = 1e100;
        size_t chosen = 0;
        for (size_t i = 0; i < regions.size(); ++i)
        {
            SmPoint3d q;
            double gap;
            check(SmApiBrepClosestPoint(regions[i].body.get(), p, q, gap), "Locating selected region");
            if (gap < best)
            {
                next = best;
                best = gap;
                chosen = i;
            }
            else next = std::min(next, gap);
        }
        if (next-best <= kDistanceTol || best > .02)
            throw py::value_error("Choose a point inside the desired surface region.");
        result.push_back(chosen);
    }
    return result;
}

Regions partition(const py::dict& spec, int depth)
{
    const auto kind = spec["kind"].cast<std::string>();
    const bool trim = kind == "Trim";
    if (!trim && kind != "Split") throw py::value_error("Choose Split or Trim.");
    auto target = sheet(spec["target"].cast<py::dict>(), depth+1);
    const auto cutter = spec["cutter"].cast<py::dict>();
    const auto tool_kind = cutter["kind"].cast<std::string>();
    std::optional<Frame> plane;
    const auto before = islands(target.get(), {}).size();
    if (trim && (tool_kind == "Plane" || tool_kind == "Curves"))
        throw py::value_error("Trim requires two finite surfaces.");
    Cuts cuts;
    BrepOwner tool;
    if (tool_kind == "Curves")
        cuts = imprint_curves(target.get(), cutter);
    else
    {
        if (tool_kind == "Plane")
        {
            plane = read_frame(cutter["frame"].cast<py::dict>());
            tool = plane_tool(target.get(), *plane);
        }
        else tool = sheet(cutter, depth+1);
    }
    Regions regions;
    if (trim)
    {
        const auto n = islands(tool.get(), {}).size();
        auto original = copy_solid(target.get());
        cuts = imprint(target.get(), copy_solid(tool.get()));
        // Imprint the same two uncut inputs in opposite order.
        const auto second = imprint(tool.get(), std::move(original));
        collect(regions, std::move(target), cuts, before, 0, plane, flag(spec, "other"), false);
        collect(regions, std::move(tool), second, n, 1, {}, flag(spec, "other2"), false);
    }
    else
    {
        if (tool) cuts = imprint(target.get(), std::move(tool));
        collect(regions, std::move(target), cuts, before, 0, plane, flag(spec, "other"), flag(spec, "both"));
    }
    const auto keep = picked(spec, "keep", regions);
    const auto remove = picked(spec, "remove", regions);
    if (!keep.empty() && !remove.empty()) throw py::value_error("Choose regions to keep or regions to remove.");
    for (int source = 0; source <= int(trim); ++source)
    {
        const auto& picks = keep.empty() ? remove : keep;
        if (std::none_of(picks.begin(), picks.end(), [&](size_t i) { return regions[i].source == source; }))
            continue;
        for (size_t i = 0; i < regions.size(); ++i)
            if (regions[i].source == source)
                regions[i].selected = (std::find(picks.begin(), picks.end(), i) != picks.end()) != keep.empty();
    }
    return regions;
}

BrepOwner retained(Regions& regions, bool trim)
{
    std::vector<BrepOwner> pieces;
    std::set<int> sources;
    for (auto& region : regions)
        if (region.selected)
        {
            sources.insert(region.source);
            pieces.push_back(std::move(region.body));
        }
    if (trim && sources.size() < 2)
        throw py::value_error("Trim requires a retained region on each surface.");
    return stitch(std::move(pieces), kDistanceTol, trim, false);
}

BrepOwner cut(const py::dict& spec, int depth)
{
    auto regions = partition(spec, depth);
    return retained(regions, spec["kind"].cast<std::string>() == "Trim");
}
} // namespace edits

py::list describe_regions(const edits::Regions& regions)
{
    py::list result;
    for (const auto& region : regions)
    {
        py::dict item;
        item["source"] = region.source;
        item["selected"] = region.selected;
        item["area"] = region.area;
        item["point"] = region.inside;
        item["mesh"] = mesh(region.body.get());
        result.append(item);
    }
    return result;
}

py::list surface_regions(const py::dict& spec)
{
    return describe_regions(edits::partition(spec, 0));
}
