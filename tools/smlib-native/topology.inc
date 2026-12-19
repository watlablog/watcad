// Additional BRep identities for external constraints and graphic properties.
// edge_refs remains the stricter list of eligible linear sweep directions.
template<class T>
std::vector<FaceKey> incident_roles(const T* item)
{
    SmTArray<SmFace*> faces;
    item->GetFaces(faces);
    std::vector<FaceKey> roles;
    for (auto* face : faces)
    {
        const auto* tag = static_cast<SmTagAttribute*>(face->FindAttribute(SM_AI_TAG));
        if (!tag || tag->m_lPrimaryID <= 0 || tag->m_lSecondaryID <= 0)
            return {};
        roles.push_back({tag->m_lPrimaryID, tag->m_lSecondaryID});
    }
    std::sort(roles.begin(), roles.end());
    return roles;
}

using EdgeSamples = std::array<Point, 3>;

EdgeSamples edge_samples(const SmEdge* edge)
{
    const auto domain = edge->GetInterval();
    EdgeSamples points;
    for (int i=0; i<3; ++i)
    {
        SmPoint3d p;
        check(edge->GetCurve()->EvaluatePoint(domain.Evaluate(.5 * i), p), "Edge point");
        points[i] = xyz(p);
    }
    return points;
}

// At a half revolution both caps lie in the same plane. The rotation
// axis separates the already validated profile from its rotated copy.
long half_turn_cap(const SmFace* face, const Frame& frame, const Axis& axis, const py::list& entities)
{
    const auto side = cross(frame.n(), axis.d);
    double source = 0;
    for (auto value : entities)
    {
        const auto e = py::cast<py::dict>(value);
        const auto candidates = e.contains("center")
            ? std::vector<PlanePoint>{e["center"].cast<PlanePoint>()}
            : e["points"].cast<std::vector<PlanePoint>>();
        for (auto p : candidates)
        {
            source = dot(sub(world(frame, p[0], p[1]), axis.o), side);
            if (std::abs(source) > kDistanceTol) break;
        }
        if (std::abs(source) > kDistanceTol) break;
    }
    if (std::abs(source) <= kDistanceTol) return 0;
    SmTArray<SmEdge*> edges;
    face->GetEdges(edges);
    for (const auto* edge : edges)
    {
        const double location = dot(sub(edge_samples(edge)[1], axis.o), side);
        if (std::abs(location) > kDistanceTol) return source * location > 0 ? 1 : 2;
    }
    return 0;
}

// Before a Boolean the source curve lies on its own wall, also for a
// full revolution whose generating edge is a seam. Match in the sketch
// frame to distinguish several hole walls owned by a single Pocket.
long curved_wall_role(const SmFace* face, const Frame& frame, const py::list& entities)
{
    SmTArray<SmEdge*> edges;
    face->GetEdges(edges);
    long role = 0;
    for (const auto* edge : edges)
    {
        const auto samples = edge_samples(edge);
        if (std::any_of(samples.begin(), samples.end(), [&](Point p) {
                return std::abs(dot(sub(p, frame.o), frame.n())) > kDistanceTol;
            })) continue;
        const auto mid = sub(samples[1], frame.o);
        const double x = dot(mid, frame.u), y = dot(mid, frame.v);
        auto match = [&](long candidate) {
            if (role && candidate != role) return false;
            role = candidate;
            return true;
        };
        for (auto value : entities)
        {
            const auto e = py::cast<py::dict>(value);
            const auto kind = e["kind"].cast<std::string>();
            const long base = 100 + e["id"].cast<long>() * 1000;
            if (kind == "circle" || kind == "arc")
            {
                const auto c = e["center"].cast<PlanePoint>();
                const double r = e["radius"].cast<double>();
                if (!std::all_of(samples.begin(), samples.end(), [&](Point p) {
                        const auto d = sub(p, world(frame, c[0], c[1]));
                        return std::abs(std::sqrt(dot(d,d)) - r) <= kDistanceTol;
                    })) continue;
                if (kind == "arc")
                {
                    const double start = e["start"].cast<double>();
                    const double theta = std::atan2(y-c[1], x-c[0]);
                    if (theta + 2*kPi*std::ceil((start-theta)/(2*kPi)) > e["end"].cast<double>())
                        continue;
                }
                if (!match(base)) return 0;
            }
            else
            {
                const auto points = e["points"].cast<std::vector<PlanePoint>>();
                const size_t count = kind == "line" ? 1 : points.size();
                for (size_t j=0; j<count; ++j)
                {
                    const auto a = points[j], b = points[(j+1)%points.size()];
                    const double dx = b[0]-a[0], dy = b[1]-a[1];
                    const double length = std::hypot(dx,dy);
                    if (length <= kDistanceTol) continue;
                    const double t = ((x-a[0])*dx + (y-a[1])*dy) / length;
                    if (t <= 0 || t >= length) continue;
                    const auto start = world(frame, a[0], a[1]);
                    const auto side = sub(mul(frame.u, dy), mul(frame.v, dx));
                    if (std::any_of(samples.begin(), samples.end(), [&](Point p) {
                            return std::abs(dot(sub(p, start), side)) > kDistanceTol*length;
                        })) continue;
                    if (!match(base + static_cast<long>(j))) return 0;
                }
            }
        }
    }
    return role;
}

py::list boundary_refs(const SmTArray<SmEdge*>& edges)
{
    py::list result;
    for (const auto* edge : edges)
    {
        const auto faces = incident_roles(edge);
        if (edge->IsSeam() || faces.size() != 2 || faces[0] == faces[1])
        {
            result.append(py::none());
            continue;
        }
        py::dict ref;
        ref["faces"] = faces;
        const auto samples = edge_samples(edge);
        if (edge->GetCurve()->IsLinear(kAngleTol))
        {
            ref["kind"] = "line";
            ref["points"] = std::array<Point,2>{samples.front(), samples.back()};
        }
        else
        {
            SmAxis2Placement placement;
            double radius = 0, start = 0, end = 0;
            if (edge->GetCurve()->IsArc(32, kDistanceTol, placement, radius, start, end))
            {
                ref["kind"] = edge->IsClosed() ? "circle" : "arc";
                ref["center"] = xyz(placement.GetOrigin());
                ref["normal"] = xyz(placement.GetZAxis());
                ref["radius"] = radius;
                // The natural curve can extend beyond the trimmed edge.
                if (!edge->IsClosed()) ref["points"] = samples;
            }
            else
                ref["kind"] = "curve";  // Appearance only.
        }
        result.append(ref);
    }
    return result;
}
