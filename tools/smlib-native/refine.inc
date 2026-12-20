// SM_BO_MERGE partitions both operands before we choose which material to
// keep. Only edges at the junction of multiple cells can leave imprints.
// MakeManifold deletes unused topology. Never dereference an old handle:
// look up only live edges of the manifold result against this set.
class TrimJunctions
{
    std::set<const SmEdge*> junctions;
    BrepOwner additions;

    struct Input
    {
        std::map<FaceKey, int> counts;
        std::set<FaceKey> target;
        std::vector<Point> vertices;

        explicit Input(SmBrep* a, SmBrep* b)
        {
            for (auto* body : {a, b})
            {
                SmTArray<SmFace*> faces;
                body->GetFaces(faces);
                for (auto* face : faces)
                {
                    const auto key = source_key(face);
                    ++counts[key];
                    if (body == a) target.insert(key);
                }
                SmTArray<SmVertex*> points;
                body->GetVertices(points);
                for (auto* vertex : points) vertices.push_back(xyz(vertex->GetPoint()));
            }
        }

        bool unique(FaceKey key) const
        {
            auto it = counts.find(key);
            return key[0] > 0 && key[1] > 0 && it != counts.end() && it->second == 1;
        }

        bool original(const SmVertex* vertex) const
        {
            const Point p = xyz(vertex->GetPoint());
            for (const auto& point : vertices)
            {
                const Point delta = sub(p, point);
                if (dot(delta, delta) <= kDistanceTol*kDistanceTol) return true;
            }
            return false;
        }
    };

    // Flat patches of different operands can become one continuous face.
    // Within an operand only reunite fragments of ONE unambiguous face.
    // G1 continuity alone would also admit a fillet meeting a flat wall.
    static bool joinable(const Input& input, SmFace* left, SmFace* right)
    {
        const auto a = source_key(left), b = source_key(right);
        if (!input.unique(a) || !input.unique(b)) return false;
        if (a == b) return true;
        if (input.target.count(a) == input.target.count(b)) return false;
        SmPoint3d p, q;
        SmVector3d n, m;
        if (!left->GetSurface()->IsPlanar(1e-7, &p, &n) ||
            !right->GetSurface()->IsPlanar(1e-7, &q, &m)) return false;
        const auto tilt = cross(xyz(n), xyz(m));
        return dot(tilt, tilt) < 1e-14 && std::abs(dot(xyz(n), sub(xyz(p), xyz(q)))) < 1e-7;
    }

    struct Group
    {
        std::set<SmFace*> faces;
        std::set<SmEdge*> edges;
        FaceKey source{};
    };

    std::vector<Group> groups(SmBrep* body, const Input& input) const
    {
        using Link = std::pair<SmFace*, SmEdge*>;
        std::map<SmFace*, std::vector<Link>> adjacent;
        SmTArray<SmEdge*> edges;
        body->GetEdges(edges);
        for (auto* edge : edges)
        {
            if (!junctions.count(edge) || edge->IsSeam() || !edge->IsTangentEdge(1e-4)) continue;
            SmTArray<SmFace*> pair;
            edge->GetFaces(pair);
            if (pair.GetSize() != 2 || pair[0] == pair[1] || !joinable(input, pair[0], pair[1])) continue;
            for (int i = 0; i < 2; ++i) adjacent[pair[i]].emplace_back(pair[1-i], edge);
        }

        std::vector<Group> result;
        std::set<SmFace*> seen;
        for (const auto& [first, links] : adjacent)
        {
            if (seen.count(first)) continue;
            Group group;
            std::set<FaceKey> target, tool;
            std::vector<SmFace*> todo{first};
            while (!todo.empty())
            {
                auto* face = todo.back();
                todo.pop_back();
                if (!seen.insert(face).second) continue;
                group.faces.insert(face);
                const auto key = source_key(face);
                (input.target.count(key) ? target : tool).insert(key);
                for (const auto& [other, edge] : adjacent.at(face))
                {
                    group.edges.insert(edge);
                    todo.push_back(other);
                }
            }
            // A tool patch must not bridge two previously separate faces.
            if (target.size() > 1 || tool.size() > 1) continue;
            group.source = target.empty() ? *tool.begin() : *target.begin();
            result.push_back(std::move(group));
        }
        return result;
    }

    // Validate the alternate union against the unrefined partition. An old
    // target face or pair of adjacent faces still present after the cut
    // must not disappear merely because we chose another construction.
    using Identities = std::set<std::vector<FaceKey>>;
    static Identities identities(SmBrep* body)
    {
        Identities keys;
        SmTArray<SmFace*> faces;
        body->GetFaces(faces);
        for (const auto* face : faces)
        {
            const auto key = source_key(face);
            if (key[0] > 0 && key[1] > 0) keys.insert({key});
        }
        SmTArray<SmEdge*> edges;
        body->GetEdges(edges);
        for (const auto* edge : edges)
        {
            const auto pair = incident_roles(edge);
            if (pair.size() == 2 && pair[0] != pair[1]) keys.insert(pair);
        }
        return keys;
    }

    static bool preserves_target(SmBrep* target, SmBrep* partition, SmBrep* joined)
    {
        const auto retained = identities(partition), after = identities(joined);
        for (const auto& key : identities(target))
            if (retained.count(key) && !after.count(key)) return false;
        return true;
    }

    static bool same_material(const py::dict& before, const py::dict& after)
    {
        for (auto key : {"solid_count", "void_count"})
            if (before[key].cast<long>() != after[key].cast<long>()) return false;
        for (auto key : {"volume", "area"})
        {
            const auto value = before[key].cast<double>();
            const auto diff = std::abs(value - after[key].cast<double>());
            if (!std::isfinite(diff) || diff > std::max(1e-7, value * 1e-7)) return false;
        }
        auto close = [](const Point& p, const Point& q) {
            const auto delta = sub(p, q);
            return dot(delta, delta) <= kDistanceTol*kDistanceTol;
        };
        const auto a = before["bounds"].cast<std::array<Point, 2>>();
        const auto b = after["bounds"].cast<std::array<Point, 2>>();
        return close(a[0], b[0]) && close(a[1], b[1]) &&
               close(before["centroid"].cast<Point>(), after["centroid"].cast<Point>());
    }

public:
    void collect(SmBrep* partition)
    {
        SmTArray<SmEdge*> edges;
        partition->GetEdges(edges);
        for (const auto* edge : edges)
            if (edge->IsSpine()) junctions.insert(edge);
    }

    // If the whole target survives, only the retained tool tips need touch
    // it. Imprinting even a rejected tip can otherwise turn a round hole
    // into non-joinable arcs with different curve parameters.
    void extract_additions(SmBrep* partition, SmTArray<SmRegion*>& retained)
    {
        SmCopyBrepMap map;
        BrepOwner copy(new (*partition->GetContext()) SmBrep(*partition, nullptr, &map, TRUE, FALSE));
        if (!copy || copy->GetCopyStatus() != SM_SUCCESS) return;
        SmTArray<SmRegion*> tips;
        for (auto* region : retained)
        {
            auto* mapped = static_cast<SmRegion*>(map.GetAt(region));
            if (!mapped) return;
            tips.Add(mapped);
        }
        if (copy->MakeManifold(&tips, FALSE) == SM_SUCCESS && copy->IsManifoldSolid() &&
            copy->SetRegionIsVoidFlagsForNestedSolids() == SM_SUCCESS)
            additions = std::move(copy);
    }

    bool refine(BrepOwner& body, SmBrep* target, SmBrep* tool) const
    {
        if (additions)
        {
            try
            {
                validated_material(additions.get());
                auto joined = boolean_on_copies(target, additions.get(), SM_BO_UNION);
                if (same_material(validated_material(body.get()), validated_material(joined.get())) &&
                    preserves_target(target, body.get(), joined.get()))
                {
                    body = std::move(joined);
                    return true;
                }
            }
            catch (const std::runtime_error&)
            {
                // The separated tips may not form a valid standalone solid.
                // Still have the original manifold and all its junctions.
            }
        }
        if (junctions.empty()) return true;
        const Input input(target, tool);
        const auto joins = groups(body.get(), input);
        if (joins.empty()) return true;
        SmTArray<SmEdge*> edges, keep_edges;
        SmTArray<SmVertex*> vertices, keep_vertices;
        std::set<SmEdge*> remove;
        std::set<SmVertex*> ends;
        for (const auto& group : joins)
            for (auto* edge : group.edges)
            {
                remove.insert(edge);
                ends.insert(edge->GetStartVertex());
                ends.insert(edge->GetEndVertex());
            }
        body->GetEdges(edges);
        body->GetVertices(vertices);
        for (auto* edge : edges)
            if (!remove.count(edge)) keep_edges.Add(edge);
        for (auto* vertex : vertices)
            if (!ends.count(vertex) || input.original(vertex)) keep_vertices.Add(vertex);

        // Simplification edits in place. Keep a valid, unsimplified result
        // until both the geometry and every proposed join have been checked.
        auto backup = copy_solid(body.get());
        const auto before = validated_material(backup.get());
        try
        {
            check(body->RemoveTopologicalEdgesAndVertices(&keep_edges, &keep_vertices),
                  "Removing partition boundaries");
            if (!same_material(before, validated_material(body.get())))
                throw std::runtime_error("The cleanup changed solid material.");

            SmTArray<SmFace*> faces;
            body->GetFaces(faces);
            std::set<SmFace*> live;
            for (auto* face : faces) live.insert(face);
            for (const auto& group : joins)
            {
                SmFace* survivor = nullptr;
                for (auto* face : group.faces)
                    if (live.count(face))
                    {
                        if (survivor) throw std::runtime_error("Incomplete boundary cleanup.");
                        survivor = face;
                    }
                if (!survivor) throw std::runtime_error("Lost face after cleanup.");
                // The kernel can retain either surface. Prefer the target's
                // identity independent of the order in which edges merged.
                if (source_key(survivor) != group.source)
                {
                    if (auto* old = survivor->FindAttribute(SM_AI_TAG)) survivor->RemoveAttribute(old);
                    survivor->AddAttribute(new (*body->GetContext())
                        SmTagAttribute(SM_AI_TAG, group.source[0], 0, SM_TI_ORDINAL, group.source[1]));
                }
            }
            if (!preserves_target(target, backup.get(), body.get()))
                throw std::runtime_error("Lost a protected boundary during cleanup.");
            return true;
        }
        catch (const std::runtime_error&)
        {
            body = std::move(backup);
            return false;
        }
    }
};
