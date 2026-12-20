// Body booleans and selectable material regions. Exact geometry stays in the
// kernel; only the separate, disposable selection meshes cross into Qt.
BrepOwner copy_solid(SmBrep* source)
{
    SmBrep* copy = nullptr;
    const auto status = SmApiBrepCopy(source, copy);
    BrepOwner result(copy);
    check(status, "SmApiBrepCopy");
    return result;
}

BrepOwner boolean_on_copies(SmBrep* a, SmBrep* b, SmBooleanOperationType op)
{
    BrepOwner first = copy_solid(a), second = copy_solid(b);
    SmBrep* result = nullptr;
    const auto status = SmApiBoolean(first.get(), second.get(), op, result);
    // The first is modified in place. SMLib consumes the second on success
    // only; on failure both objects are still allocated but may be modified.
    if (status == SM_SUCCESS) second.release();
    check(status, "Body Boolean");
    if (result != first.get()) throw std::runtime_error("Unexpected Boolean ownership.");
    return first;
}

std::array<SmRegion*, 2> region_pair(const SmFace* face)
{
    SmFaceuse *first, *second;
    face->GetFaceuses(first, second);
    return {first->GetRegion(), second->GetRegion()};
}

void check_region_contacts(SmBrep* body)
{
    // The kernel's IsManifoldSolid tests edges. A single shared point is
    // also an invalid connection between independently removable solids.
    SmTArray<SmVertex*> vertices;
    body->GetVertices(vertices);
    for (auto* vertex : vertices)
    {
        SmTArray<SmRegion*> adjacent;
        vertex->GetRegions(adjacent);
        SmRegion* material = nullptr;
        for (auto* region : adjacent)
            if (!region->IsVoid())
            {
                if (material && material != region)
                    throw std::runtime_error("Bodies must not meet only at a point.");
                material = region;
            }
    }
}

py::dict validated_material(SmBrep* body)
{
    if (!body->GetNumFaces()) throw std::runtime_error("The operation would leave no material.");
    if (!body->IsManifoldSolid())
        throw std::runtime_error("Invalid solid. Avoid contact only along an edge or at a point.");
    auto metrics = measure(body);
    const double volume = metrics["volume"].cast<double>();
    if (!metrics["valid"].cast<bool>() || !metrics["manifold"].cast<bool>()
        || metrics["solid_count"].cast<long>() < 1 || !std::isfinite(volume) || volume <= 1e-9)
        throw std::runtime_error("The operation must leave valid solid material.");
    if (metrics["solid_count"].cast<long>() > 1) check_region_contacts(body);
    return metrics;
}

double solid_volume(SmBrep* body)
{
    double volume = 0;
    check(SmApiBrepComputeVolume(body, 1e-7, volume), "Solid volume");
    return volume;
}

SmRegion* region_at(SmBrep* body, const Point& sample)
{
    SmPointClassification hit;
    if (body->Point3DClassify(pt(sample), SmZoneTol3d(1e-6), TRUE, hit) != SM_SUCCESS ||
        hit.GetPointClass() != SM_PC_REGION) return nullptr;
    return static_cast<SmRegion*>(hit.GetObject());
}

struct BooleanCell
{
    SmRegion* region;
    std::string side, key;
    double volume;
    std::vector<SmFace*> faces;
};

double cell_volume(SmRegion* region)
{
    SmTArray<SmVector3d> moments;
    moments.SetSize(8);
    double area, volume;
    check(region->ComputePreciseProperties(1e-7, SmPoint3d(0, 0, 0), 0, area, volume, moments),
          "Boolean region volume");
    volume = std::abs(volume);
    if (!std::isfinite(volume) || volume <= 1e-9)
        throw std::runtime_error("A Boolean region has no measurable volume.");
    return volume;
}

// Probe the actual volume, not the face centroid or the bounds center (both
// can be outside a concave cell). The partition itself confirms containment.
std::string cell_side(SmBrep* partition, SmBrep* a, SmBrep* b, const BooleanCell& cell)
{
    for (const auto* face : cell.faces)
    {
        SmPoint3d inside;
        if (face->CalculateAnInternalPoint(inside) != SM_SUCCESS) continue;
        for (int axis = 0; axis < 3; ++axis)
            for (double shift : {1e-4, -1e-4, 1e-5, -1e-5})
            {
                Point probe = xyz(inside);
                probe[axis] += shift;
                if (region_at(partition, probe) != cell.region) continue;
                const auto *ra = region_at(a, probe), *rb = region_at(b, probe);
                if (!ra || !rb) continue;
                if (!ra->IsVoid()) return rb->IsVoid() ? "target" : "common";
                if (!rb->IsVoid()) return "tool";
                return "void";
            }
    }
    throw std::runtime_error("Cannot classify a split region. Check the intersection of the two bodies.");
}

std::string cell_key(const BooleanCell& cell)
{
    std::set<FaceKey> support;
    for (const auto* face : cell.faces)
    {
        const auto key = source_key(face);
        if (key[0] > 0) support.insert(key);
    }
    if (support.empty()) throw std::runtime_error("A region has no traceable faces.");
    std::string key = cell.side;
    for (const auto& face : support)
    {
        key += face == *support.begin() ? "/" : ",";
        key += std::to_string(face[0]) + ":" + std::to_string(face[1]);
    }
    return key;
}

std::vector<BooleanCell> partition_cells(SmBrep* partition, SmBrep* a, SmBrep* b)
{
    std::vector<BooleanCell> cells;
    std::set<std::string> names;
    SmTArray<SmRegion*> regions;
    partition->GetRegions(regions);
    for (auto* region : regions)
    {
        if (region->IsInfiniteRegion()) continue;
        BooleanCell cell{region};
        SmTArray<SmShell*> shells;
        region->GetShells(shells);
        for (const auto* shell : shells)
        {
            SmTArray<SmFaceuse*> uses;
            shell->GetFaceuses(uses);
            for (auto* use : uses) cell.faces.push_back(use->GetFace());
        }
        cell.side = b ? cell_side(partition, a, b, cell) : (region->IsVoid() ? "cavity" : "target");
        if (cell.side == "void") continue;
        cell.key = cell_key(cell);
        if (!names.insert(cell.key).second)
            throw std::runtime_error("These split regions have ambiguous references. Choose another tool.");
        cell.volume = cell_volume(region);
        cells.push_back(std::move(cell));
    }
    return cells;
}

py::list cell_meshes(SmBrep* partition, const std::vector<BooleanCell>& cells)
{
    const auto data = mesh(partition, nullptr, nullptr, true);
    const auto points = data["points"].cast<std::vector<Point>>();
    using Triangle = std::array<int, 3>;
    const auto triangles = data["triangles"].cast<std::vector<Triangle>>();
    const auto indices = data["triangle_face_ids"].cast<std::vector<int>>();
    SmTArray<SmFace*> faces;
    check(SmApiGetFaces(partition, faces), "SmApiGetFaces");
    std::map<SmFace*, std::vector<size_t>> by_face;
    for (size_t i = 0; i < triangles.size(); ++i)
        by_face[faces[indices[i]]].push_back(i);
    std::set<SmRegion*> material;
    for (const auto& cell : cells)
        if (cell.side != "cavity") material.insert(cell.region);

    py::list result;
    for (const auto& cell : cells)
    {
        std::map<int, int> local;
        std::vector<Point> vertices;
        std::vector<Triangle> surface, selectable;
        for (auto* face : cell.faces)
        {
            const auto pair = region_pair(face);
            const auto other = pair[0] == cell.region ? pair[1] : pair[0];
            const bool exposed = cell.side == "cavity" || !material.count(other);
            // SmTess::OutputToPolyBrep orients each face toward the infinite
            // region, otherwise opposite the upward faceuse. Each side of an
            // internal interface instead needs its own outward orientation.
            const auto up = face->GetUpwardFaceuse()->GetRegion();
            const bool reverse = !up->IsInfiniteRegion() && up == other;
            for (size_t i : by_face.at(face))
            {
                Triangle tri = triangles[i];
                if (reverse) std::swap(tri[1], tri[2]);
                for (int& index : tri)
                {
                    const auto [it, inserted] = local.emplace(index, static_cast<int>(vertices.size()));
                    if (inserted) vertices.push_back(points[index]);
                    index = it->second;
                }
                surface.push_back(tri);
                if (exposed) selectable.push_back(tri);
            }
        }
        py::dict item, display;
        item["key"] = cell.key;
        item["side"] = cell.side;
        item["volume"] = cell.volume;
        display["points"] = vertices;
        display["triangles"] = surface;
        display["pick_triangles"] = selectable;
        item["mesh"] = display;
        result.append(item);
    }
    return result;
}

using CellKeys = std::set<std::string>;
CellKeys selected_keys(const py::dict& feature, const char* field)
{
    if (!feature.contains(field)) return {};
    const auto keys = feature[field].cast<std::vector<std::string>>();
    return {keys.begin(), keys.end()};
}

#include "refine.inc"

enum class RetainedMaterial { Target, Tool, Partition };

RetainedMaterial retain_cells(SmBrep* partition, const std::vector<BooleanCell>& cells,
                              const py::dict& feature, TrimJunctions* cleanup)
{
    auto keep = selected_keys(feature, "keep");
    auto remove = selected_keys(feature, "remove");
    auto fill = selected_keys(feature, "fill");
    std::set<std::string> restricted;
    for (const auto& cell : cells)
        if (keep.count(cell.key)) restricted.insert(cell.side);

    SmTArray<SmRegion*> chosen;
    double volume = 0;
    bool full_target = true, full_tool = true;
    SmTArray<SmRegion*> additions;
    bool kept_target_only = false;
    for (const auto& cell : cells)
    {
        bool retain = cell.side == "common";
        if (cell.side == "cavity")
            retain = fill.erase(cell.key) != 0;
        else if (!retain)
        {
            const bool wanted = keep.erase(cell.key) != 0;
            const bool unwanted = remove.erase(cell.key) != 0;
            if (wanted && unwanted) throw std::runtime_error("A region cannot be both kept and removed.");
            retain = !unwanted && (wanted || !restricted.count(cell.side));
        }
        // Compare membership, not just total volume. Equal volumes can
        // represent quite different selections, e.g. two equal-sized arms.
        if (cell.side == "target")
        {
            full_target &= retain;
            kept_target_only |= retain;
        }
        if (cell.side == "tool")
        {
            full_tool &= retain;
            if (retain) additions.Add(cell.region);
        }
        if (retain)
        {
            chosen.Add(cell.region);
            volume += cell.volume;
        }
    }
    if (!keep.empty() || !remove.empty() || !fill.empty())
        throw std::runtime_error("A selected region has changed or disappeared. Select the regions again.");
    if (chosen.GetSize() == 0) throw std::runtime_error("The operation would leave no material.");
    if (cleanup)
    {
        if (full_target && !additions.GetSize()) return RetainedMaterial::Target;
        if (full_tool && !kept_target_only) return RetainedMaterial::Tool;
        cleanup->collect(partition);
        if (full_target) cleanup->extract_additions(partition, additions);
    }
    check(partition->MakeManifold(&chosen, FALSE), "Joining selected regions");
    if (!partition->IsManifoldSolid())
        throw std::runtime_error("The selected regions do not form valid solid material.");
    // MakeManifold marks every bounded region as solid, including cavities.
    check(partition->SetRegionIsVoidFlagsForNestedSolids(), "Restoring nested voids");
    if (std::abs(solid_volume(partition) - volume) > std::max(1e-6, volume * 1e-6))
        throw std::runtime_error("The result does not match the selected region volumes.");
    return RetainedMaterial::Partition;
}

using BooleanLineage = std::pair<FaceKey, std::set<FaceKey>>;

long boolean_role(const BooleanLineage& lineage)
{
    // Match the fillet convention. Inserting a new patch earlier in topology
    // order must never reassign an old sketch support to a different patch.
    unsigned long hash = 14695981039346656037UL;
    auto mix = [&](const FaceKey& key) {
        for (long item : key) hash = (hash ^ static_cast<unsigned long>(item)) * 1099511628211UL;
    };
    mix(lineage.first);
    for (const auto& neighbor : lineage.second) mix(neighbor);
    return 1 + (hash & (kCornerRole - 1));
}

// Preserve the original identity of every unambiguous target face. Any
// copied tool face or split target face now belongs to this Boolean.
py::list tag_boolean(SmBrep* result, SmBrep* target, const py::dict& feature, py::list& role_map)
{
    const auto id = feature["id"].cast<long>();
    std::set<FaceKey> owned;
    SmTArray<SmFace*> faces;
    if (target)
    {
        target->GetFaces(faces);
        for (auto* face : faces) owned.insert(source_key(face));
    }
    result->GetFaces(faces);
    std::map<FaceKey, int> counts;
    for (auto* face : faces) ++counts[source_key(face)];
    std::map<SmFace*, std::set<FaceKey>> neighbors;
    SmTArray<SmEdge*> edges;
    result->GetEdges(edges);
    for (auto* edge : edges)
    {
        SmTArray<SmFace*> pair;
        edge->GetFaces(pair);
        if (pair.GetSize() == 2 && pair[0] != pair[1])
            for (int i = 0; i < 2; ++i) neighbors[pair[i]].insert(source_key(pair[1-i]));
    }
    std::map<BooleanLineage, std::vector<SmFace*>> groups;
    for (auto* face : faces)
    {
        const auto key = source_key(face);
        if (owned.count(key) && key[1] > 0 && counts[key] == 1) continue;
        // Neighbors disambiguate split patches. A unique source face does
        // not need them, so an unrelated hole can be added without rebinding.
        groups[{key, counts[key] > 1 ? neighbors[face] : std::set<FaceKey>{}}].push_back(face);
    }
    // A copied history has new feature IDs. Its remapped source tags retain
    // the old roles already used by later operations on the copied body.
    std::map<BooleanLineage, long> preserved;
    std::set<long> used;
    if (feature.contains("role_map"))
        for (auto value : feature["role_map"].cast<py::list>())
        {
            const auto record = py::cast<py::dict>(value);
            auto adjacent = record["neighbors"].cast<std::vector<FaceKey>>();
            BooleanLineage key{record["source"].cast<FaceKey>(), {adjacent.begin(), adjacent.end()}};
            const auto role = record["role"].cast<long>();
            if (role <= 0 || !preserved.emplace(key, role).second || !used.insert(role).second)
                throw std::runtime_error("Invalid Boolean face mapping.");
        }
    py::list sources;
    for (const auto& [lineage, patches] : groups)
    {
        const bool copied = preserved.count(lineage);
        const long role = copied ? preserved.at(lineage) : boolean_role(lineage);
        if (!copied && !used.insert(role).second)
            throw std::runtime_error("Ambiguous Boolean face mapping.");
        py::dict record;
        record["role"] = role;
        record["source"] = lineage.first;
        record["neighbors"] = std::vector<FaceKey>(lineage.second.begin(), lineage.second.end());
        role_map.append(record);
        // Duplicate roles intentionally remain ambiguous rather than choosing
        // one of two indistinguishable patches by tessellator order.
        py::dict source;
        source["role"] = role;
        source["feature"] = lineage.first[0];
        source["source_role"] = lineage.first[1];
        sources.append(source);
        for (auto* face : patches)
        {
            if (auto* old = face->FindAttribute(SM_AI_TAG)) face->RemoveAttribute(old);
            face->AddAttribute(new (*result->GetContext())
                SmTagAttribute(SM_AI_TAG, id, 0, SM_TI_ORDINAL, role));
        }
    }
    return sources;
}

BrepOwner combine_material(SmBrep* a, SmBrep* b, const py::dict& feature, py::dict& regions,
                           py::dict& warnings, py::dict& sources, py::dict& role_maps)
{
    const auto kind = feature["kind"].cast<std::string>();
    const auto id = feature["id"].cast<long>();
    const auto fid = py::int_(id);
    const bool lumps = kind == "RemoveLump";
    const bool trim = kind == "UnionTrim";
    const bool subtract = kind == "Remove" || (kind == "Assemble" && feature.contains("tool_negative")
                                                  && feature["tool_negative"].cast<bool>());
    const bool analyze = feature.contains("analyze") && feature["analyze"].cast<bool>();
    py::list role_map;
    role_maps[fid] = role_map;
    if (!a && (subtract || lumps || trim || kind == "Intersect"))
        throw std::runtime_error("Choose a target body containing material.");
    if (!b && !lumps)
    {
        if (trim || kind == "Intersect")
            throw std::runtime_error("Choose a tool body containing material.");
        warnings[fid] = "The tool body is empty. The target is unchanged.";
        return {};
    }
    BrepOwner result;
    if (lumps || trim)
    {
        // SM_BO_MERGE keeps the partition faces. A region is a connected
        // volume, unlike an exterior shell which can enclose other solids.
        result = lumps ? copy_solid(a) : boolean_on_copies(a, b, SM_BO_MERGE);
        auto cells = partition_cells(result.get(), a, b);
        if (analyze)
        {
            regions[fid] = cell_meshes(result.get(), cells);
            return {};
        }
        if (trim && std::none_of(cells.begin(), cells.end(), [](const BooleanCell& cell) {
                return cell.side == "common";
            }))
            throw std::runtime_error("Union Trim requires two bodies with a shared volume.");
        if (selected_keys(feature, "keep").empty() && selected_keys(feature, "remove").empty()
            && selected_keys(feature, "fill").empty())
            throw std::runtime_error("Select a region to keep, remove or fill.");
        // Older parts may reference the split face IDs. Replay their original
        // topology, including when a newer feature is appended to the body.
        const bool refine = trim && feature.contains("refine") && feature["refine"].cast<bool>();
        TrimJunctions junctions;
        const auto material = retain_cells(result.get(), cells, feature, refine ? &junctions : nullptr);
        if (material == RetainedMaterial::Target)
        {
            // Even a successful face merge may leave an original circle as
            // two arcs. Keep the target BRep, including its exact references.
            warnings[fid] = "The selected regions leave the target unchanged.";
            return {};
        }
        if (material == RetainedMaterial::Tool)
            result = copy_solid(b);
        else if (refine && !junctions.refine(result, a, b))
            warnings[fid] = "Some boundaries were retained to preserve the solid and its references.";
    }
    else if (!a)
        result = copy_solid(b);
    // SMLib's standard union, difference and intersection already run
    // BooleanPostProcess on their intersection edges. Remove Lump creates
    // no intersection edges. Never simplify the entire accumulated solid.
    else
        result = boolean_on_copies(a, b, subtract ? SM_BO_DIFFERENCE :
                                   kind == "Intersect" ? SM_BO_INTERSECTION : SM_BO_UNION);

    if (!result->GetNumFaces()) throw std::runtime_error("The operation would leave no material.");
    if (!result->IsManifoldSolid())
        throw std::runtime_error("Invalid solid. Avoid contact only along an edge or at a point.");
    if (a && std::abs(solid_volume(result.get()) - solid_volume(a)) < 1e-8)
    {
        if (!trim && !lumps)
        {
            warnings[fid] = subtract ? "The bodies have no shared volume. The target is unchanged."
                          : kind == "Intersect" ? "The tool contains the target. The target is unchanged."
                          : "The target already contains the tool. The target is unchanged.";
            return {};
        }
        if (!warnings.contains(fid))
            warnings[fid] = "The selected regions leave the same total volume as the target.";
    }
    sources[fid] = tag_boolean(result.get(), a, feature, role_map);
    return result;
}
