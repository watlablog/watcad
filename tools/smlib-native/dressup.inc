// Dress-up operations are evaluated against the current body's live BRep.
// Resolve topology from the owning feature and face role, never a mesh index.
FaceKey source_key(const SmFace* face)
{
    auto* tag = static_cast<const SmTagAttribute*>(face->FindAttribute(SM_AI_TAG));
    return tag ? FaceKey{tag->m_lPrimaryID, tag->m_lSecondaryID} : FaceKey{};
}

struct DressEdge
{
    SmEdge* edge;
    EdgeKey faces;
    long owner, role;
    double offset0, offset1;
};

// The API wrapper discards the solver's error information. Use the same
// executive and parameters here, copying values before it releases its data.
struct FilletFailure { py::dict detail; };

void fillet_edges(SmBrep* body, SmTArray<SmEdge*>& edges, double radius,
                  const std::vector<DressEdge>& selected)
{
    // A failed merge may already have consumed topology. Only compare handles
    // against this pre-operation index, never dereference them after failure.
    struct Vertex { Point point; std::vector<long> roles; };
    std::map<const SmVertex*, Vertex> vertices;
    for (const auto& target : selected)
    {
        for (auto* v : {target.edge->GetStartVertex(), target.edge->GetEndVertex()})
        {
            if (!v) continue;
            auto& entry = vertices[v];
            entry.point = xyz(v->GetPoint());
            if (entry.roles.empty() || entry.roles.back() != target.role)
                entry.roles.push_back(target.role);
        }
    }
    SmFilletExecutive exec(*body->GetContext(), body);
    exec.SetDoGlobalMerge(TRUE);
    auto status = exec.SetFilletParameters(body, edges, SM_FSG_CIRCULAR, SM_FS_CONST_RADIUS,
        radius, nullptr, -1., -1., -1., -1., 1, 1.);
    const bool configured = status == SM_SUCCESS;
    if (configured) status = exec.DoFillet();
    const bool ready_to_stitch = status == SM_SUCCESS;
    if (ready_to_stitch) status = body->StitchAndOrient();
    if (status == SM_SUCCESS) return;

    auto* info = exec.GetFilletErrorInfo();
    const auto code = info->GetErrorCode();
    const char* stage = "other";
    if (!configured || code == SM_FILERR_INVALID_INPUT) stage = "input";
    else if (ready_to_stitch || code == SM_FILERR_BAD_MERGE) stage = "merge";
    else if (code == SM_FILERR_VERTEX_PROBLEM) stage = "corner";
    else if (code == SM_FILERR_EDGE_PROBLEM) stage = "surface";
    std::vector<long> roles;
    py::dict detail;
    if (auto found = vertices.find(info->m_pFilletedVertex); found != vertices.end())
    {
        detail["location"] = found->second.point;
        roles = found->second.roles;
    }
    else
    {
        if (info->m_vLocation.IsInitialized()) detail["location"] = xyz(info->m_vLocation);
        for (const auto& target : selected)
            if (target.edge == info->m_pFilletedEdge) roles.push_back(target.role);
    }
    detail["code"] = static_cast<int>(code);
    detail["status"] = static_cast<int>(status);
    detail["stage"] = stage;
    detail["roles"] = roles;
    detail["message"] = code == SM_FILERR_OK ? "Cannot fillet these edges." : info->m_cComment;
    throw FilletFailure{detail};
}

// At interior samples on a constant-radius blend, at least one principal
// curvature must be +/- 1/R. This also checks toroidal hole rims. A three-way
// spherical joint has the requested radius in both directions.
void check_blend_radius(const SmFace* face, double radius, bool joint)
{
    const auto domain = face->GetUVDomain();
    int samples = 0;
    for (double u : {.25, .5, .75})
        for (double v : {.25, .5, .75})
        {
            const SmPoint2d uv(domain.EvaluateU(u), domain.EvaluateV(v));
            SmPointClassification classification;
            check(face->PointClassify(uv, SmZoneTol3d(kDistanceTol), FALSE, TRUE, classification),
                  "Fillet interior sample");
            if (classification.GetPointClass() != SM_PC_FACE) continue;
            double gaussian, mean, first, second;
            SmVector3d metric, form, tangent1, tangent2;
            check(face->GetSurface()->EvaluateGeometric(uv, TRUE, TRUE, gaussian, mean, first,
                second, metric, form, tangent1, tangent2), "Fillet curvature");
            auto matches = [radius](double curvature) {
                return std::isfinite(curvature) && curvature != 0.
                    && std::abs(1. / std::abs(curvature) - radius) <= kDistanceTol;
            };
            if (joint ? !(matches(first) && matches(second)) : !(matches(first) || matches(second)))
                throw std::runtime_error("A rebuilt fillet does not match the requested radius.");
            ++samples;
        }
    if (samples < 3) throw std::runtime_error("Cannot verify the rebuilt fillet radius.");
}

// Python assigns 62-bit stable edge roles. Reserve the next bit for corners.
constexpr long kCornerRole = 1L << 62;
using JointCorners = std::map<std::set<long>, FaceKey>;

// A fillet or bevel shares its two rails with the two original faces. The
// kernel copies their SM_AI_TAG values, but creates the new faces untagged.
// Retain the input roles through both size edits and edge reordering.
void tag_dress_faces(SmBrep* body, const std::vector<DressEdge>& selected,
                     JointCorners joints)
{
    const bool combined = !joints.empty();
    std::map<SmFace*, std::set<SmFace*>> adjacent;
    SmTArray<SmEdge*> edges;
    body->GetEdges(edges);
    for (auto* edge : edges)
    {
        SmTArray<SmFace*> pair;
        edge->GetFaces(pair);
        if (pair.GetSize() != 2 || pair[0] == pair[1]) continue;
        for (int i = 0; i < 2; ++i)
            if (!pair[i]->FindAttribute(SM_AI_TAG)) adjacent[pair[i]].insert(pair[1-i]);
    }
    std::map<SmFace*, FaceKey> assigned;
    std::set<long> used;
    std::map<SmFace*, FaceKey> corners;
    for (const auto& [face, neighbors] : adjacent)
    {
        std::set<FaceKey> sources;
        for (auto* neighbor : neighbors) sources.insert(source_key(neighbor));
        for (const auto& target : selected)
        {
            if (!sources.count(target.faces[0]) || !sources.count(target.faces[1])) continue;
            if (!assigned.emplace(face, FaceKey{target.owner, target.role}).second || !used.insert(target.role).second)
                throw std::runtime_error("The new faces are ambiguous. Try fewer edges.");
            if (combined) check_blend_radius(face, target.offset0, false);
        }
    }
    if (assigned.size() != selected.size())
        throw std::runtime_error("Some edges could not be dressed. Try a smaller size or fewer edges.");
    // Shared three-way corner patches have no source edge. Their sorted
    // adjoining rail roles identify them independently of face enumeration.
    for (const auto& [face, neighbors] : adjacent)
    {
        if (assigned.count(face)) continue;
        std::set<long> meeting, owners;
        for (auto* neighbor : neighbors)
            if (assigned.count(neighbor))
            {
                const auto& key = assigned.at(neighbor);
                owners.insert(key[0]);
                meeting.insert(key[1]);
            }
        if (owners.size() > 1)
        {
            // A propagated edge became a corner. Its logical owner may be
            // an intermediate feature, not the final one in the group.
            auto joint = joints.find(meeting);
            if (joint == joints.end() || !used.insert(joint->second[1]).second)
                throw std::runtime_error("Unexpected or ambiguous shared fillet corner.");
            check_blend_radius(face, selected.front().offset0, true);
            corners.emplace(face, joint->second);
            joints.erase(joint);
            continue;
        }
        unsigned long hash = 14695981039346656037UL;
        for (long role : meeting) hash = (hash ^ static_cast<unsigned long>(role)) * 1099511628211UL;
        const long role = kCornerRole | (hash & (kCornerRole - 1));
        if (meeting.size() < 2 || !used.insert(role).second)
            throw std::runtime_error("A corner could not be identified. Try fewer edges.");
        corners.emplace(face, FaceKey{*owners.begin(), role});
    }
    if (!joints.empty()) throw std::runtime_error("A shared fillet corner is missing.");
    assigned.merge(corners);
    for (const auto& [face, key] : assigned)
        face->AddAttribute(new (*body->GetContext()) SmTagAttribute(SM_AI_TAG, key[0], 0, SM_TI_ORDINAL, key[1]));
}

void dress_solid(SmBrep* body, const py::dict& feature, const std::set<long>& previous,
                 const std::map<long, long>& ranks)
{
    const auto id = feature["id"].cast<long>();
    const bool fillet = feature["kind"].cast<std::string>() == "EdgeFillet";
    const double radius = fillet ? feature["radius"].cast<double>() : 0;
    const auto valid = [body](double value) {
        return std::isfinite(value) && SmFilletExecutive::IsRadiusSupported(value, body->GetTolerance());
    };
    if (fillet && !valid(radius)) throw std::runtime_error("Enter a valid positive radius.");
    SmTArray<SmEdge*> all;
    body->GetEdges(all);
    const auto boundaries = boundary_refs(all);
    using BoundaryKey = std::pair<EdgeKey, std::string>;
    std::map<BoundaryKey, SmEdge*> lookup;
    for (ULONG i = 0; i < all.GetSize(); ++i)
    {
        if (boundaries[i].is_none()) continue;
        const auto ref = boundaries[i].cast<py::dict>();
        const BoundaryKey key{ref["faces"].cast<EdgeKey>(), ref["kind"].cast<std::string>()};
        auto [it, unique] = lookup.emplace(key, all[i]);
        if (!unique) it->second = nullptr;
    }
    std::vector<DressEdge> selected;
    SmTArray<SmEdge*> edges;
    std::set<long> roles;
    for (auto item : feature["edges"].cast<py::list>())
    {
        auto ref = py::cast<py::dict>(item);
        auto key = ref["faces"].cast<EdgeKey>();
        const auto role = ref["role"].cast<long>();
        if (key[1] < key[0]) std::swap(key[0], key[1]);
        const auto it = lookup.find({key, ref["kind"].cast<std::string>()});
        if (it == lookup.end()) throw std::runtime_error("The selected edge is missing after an earlier edit.");
        SmEdge* match = it->second;
        if (!match) throw std::runtime_error("The selected edge is ambiguous after an earlier edit.");
        auto* use = match->GetBlendEdgeuse();
        if (!use || match->IsSeam() || match->IsTangentEdge(1.e-4))
            throw std::runtime_error("Select a sharp edge between two faces.");
        if (role <= 0 || role >= kCornerRole || !roles.insert(role).second || edges.IsIn(match))
            throw std::runtime_error("Remove duplicate edge selections.");
        const long owner = ref.contains("owner_id") ? ref["owner_id"].cast<long>() : id;
        if (owner != id && !previous.count(owner))
            throw std::runtime_error("Unknown fillet owner.");
        DressEdge target{match, key, owner, role, radius, radius};
        if (!fillet)
        {
            const auto first = ref["first"].cast<FaceKey>();
            if (key[0] != first && key[1] != first)
                throw std::runtime_error("The chamfer reference face does not belong to the selected edge.");
            const double a = ref["d1"].cast<double>(), b = ref["d2"].cast<double>();
            const double beta = ref["beta"].cast<double>() * kPi / 180.;
            if (!(beta > 0 && beta < kPi && valid(a) && valid(b)))
                throw std::runtime_error("Enter valid chamfer distances and angle.");
            // Perpendicular feet of the two surface offsets must be the
            // requested setbacks along the respective faces. For a right
            // angle the offset on the first face equals the second setback.
            target.offset0 = (b - a * std::cos(beta)) / std::sin(beta);
            target.offset1 = (a - b * std::cos(beta)) / std::sin(beta);
            if (!std::isfinite(target.offset0) || !std::isfinite(target.offset1))
                throw std::runtime_error("The chamfer distances are too large.");
            if (source_key(use->GetFace()) != first) std::swap(target.offset0, target.offset1);
        }
        selected.push_back(target);
        edges.Add(match);
    }
    if (selected.empty()) throw std::runtime_error("Select one or more edges.");
    JointCorners joints;
    if (!previous.empty())
    {
        std::map<long, long> rail_owners;
        std::set<long> participants;
        for (const auto& edge : selected)
        {
            rail_owners.emplace(edge.role, edge.owner);
            participants.insert(edge.owner);
        }
        if (participants.size() != previous.size() + 1)
            throw std::runtime_error("A combined fillet has no input edges.");
        if (!feature.contains("joint_corners")) throw std::runtime_error("Missing fillet corner mapping.");
        for (auto item : feature["joint_corners"].cast<py::list>())
        {
            const auto joint = py::cast<py::dict>(item);
            const auto rails = joint["meeting"].cast<std::vector<long>>();
            const auto role = joint["role"].cast<long>();
            const auto owner = joint.contains("owner_id") ? joint["owner_id"].cast<long>() : id;
            // A face perimeter can include the end arc of one earlier
            // round. Its patch joins that exact rail to two new rails.
            const bool from_arc = joint.contains("arc_owner");
            const auto arc_rail = from_arc ? joint["arc_owner"].cast<long>() : 0L;
            const std::set<long> meeting(rails.begin(), rails.end());
            int owned = 0;
            for (long rail : meeting)
            {
                auto found = rail_owners.find(rail);
                if (found == rail_owners.end() || !participants.count(owner)
                    || ranks.at(found->second) > ranks.at(owner))
                    throw std::runtime_error("Missing or later fillet corner rail.");
                if (found->second == owner) ++owned;
                else if (from_arc && rail != arc_rail)
                    throw std::runtime_error("The fillet corner does not match its original arc.");
            }
            if (rails.size() != 3 || meeting.size() != 3 || role <= 0 || role >= kCornerRole
                || owned != (from_arc ? 2 : 1) || !joints.emplace(meeting, FaceKey{owner, role}).second)
                throw std::runtime_error("Ambiguous fillet corner mapping.");
        }
        if (joints.empty()) throw std::runtime_error("Missing fillet corner mapping.");
    }
    if (fillet)
        fillet_edges(body, edges, radius, selected);
    else
    {
        auto& context = *body->GetContext();
        SmLinearCrossSectionFSG linear;
        SmMakeSurfaceBlendSIH handler(1.);
        SmFilletExecutive exec(context, body);
        exec.SetSelfIntersectionHandler(&handler);
        for (auto& target : selected)
        {
            auto* use = target.edge->GetBlendEdgeuse();
            auto* solver = new(context) SmConstantRadiusFS(context, 4*target.edge->GetTolerance(),
                kPi/6, kPi/90, target.offset0, use, &target.offset1);
            if (!solver->GetEdgeuse(0))
            {
                delete solver;
                throw std::runtime_error("The chamfer could not be placed on this edge.");
            }
            solver->SetFilletSurfaceGenerator(&linear);
            check(exec.LoadFilletSolver(solver), "Chamfer solver");
        }
        if (exec.CreateFilletCorners() != SM_SUCCESS || exec.DoFilleting() != SM_SUCCESS
            || body->StitchAndOrient() != SM_SUCCESS)
            throw std::runtime_error("Cannot chamfer these edges. Try smaller dimensions or change the selection.");
    }
    tag_dress_faces(body, selected, std::move(joints));
}
