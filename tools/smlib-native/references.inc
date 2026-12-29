// Feature references are resolved on the BRep immediately preceding each
// operation. No persistent reference uses a mesh index or a native pointer.
using FaceKey = std::array<long, 2>;
using EdgeKey = std::array<FaceKey, 2>;
using PlanePoint = std::array<double, 2>;
using PlaneLine = std::array<PlanePoint, 2>;
struct Axis { Point o, d; };
constexpr double kDistanceTol = 1e-5;
constexpr double kAngleTol = 1e-6;
constexpr double kPi = 3.14159265358979323846;

Frame sketch_frame(const py::dict& frames, py::handle id)
{
    if (!frames.contains(id))
        throw std::runtime_error("The referenced sketch is missing or later in history.");
    return read_frame(frames[id].cast<py::dict>());
}

// The two uniquely tagged planar faces identify a straight BRep edge.
// The cross product in key order fixes its sign independently of tessellation
// and the kernel's choice of start vertex. Reject split or coincident roles.
py::list edge_refs(const SmTArray<SmEdge*>& edges, const py::list& faces)
{
    std::map<FaceKey, Point> normals;
    std::map<FaceKey, int> counts;
    for (auto value : faces)
    {
        const auto face = py::cast<py::dict>(value);
        const FaceKey key{face["feature"].cast<long>(), face["role"].cast<long>()};
        ++counts[key];
        if (key[0] > 0 && key[1] > 0 && face["planar"].cast<bool>())
            normals[key] = read_frame(face["frame"].cast<py::dict>()).n();
    }
    py::list result;
    std::map<EdgeKey, ULONG> seen;
    for (ULONG i = 0; i < edges.GetSize(); ++i)
    {
        result.append(py::none());
        const auto* edge = edges[i];
        if (!edge || !edge->GetCurve() || !edge->GetCurve()->IsLinear(1e-6))
            continue;
        SmTArray<SmFace*> adjacent;
        edge->GetFaces(adjacent);
        if (adjacent.GetSize() != 2)
            continue;
        EdgeKey key{};
        for (int j = 0; j < 2; ++j)
        {
            const auto* tag = static_cast<SmTagAttribute*>(adjacent[j]->FindAttribute(SM_AI_TAG));
            if (tag)
                key[j] = {tag->m_lPrimaryID, tag->m_lSecondaryID};
        }
        if (key[1] < key[0]) std::swap(key[0], key[1]);
        if (counts[key[0]] != 1 || counts[key[1]] != 1 || !normals.count(key[0]) || !normals.count(key[1]))
            continue;
        auto inserted = seen.emplace(key, i);
        if (!inserted.second)
        {
            result[inserted.first->second] = py::none();
            continue;
        }
        const Point dir = cross(normals.at(key[0]), normals.at(key[1]));
        if (dot(dir, dir) <= kAngleTol*kAngleTol)
            continue;
        SmPoint3d start, end;
        const auto span = edge->GetInterval();
        check(edge->GetCurve()->EvaluatePoint(span.GetMin(), start), "Edge start");
        check(edge->GetCurve()->EvaluatePoint(span.GetMax(), end), "Edge end");
        Point a = xyz(start), b = xyz(end);
        if (dot(sub(b, a), sub(b, a)) < kDistanceTol*kDistanceTol)
            continue;
        if (dot(sub(b, a), dir) < 0) std::swap(a, b);
        py::dict ref;
        ref["kind"] = "edge";
        ref["faces"] = key;
        ref["points"] = std::array<Point, 2>{a, b};
        result[i] = ref;
    }
    return result;
}

Axis resolve_edge(SmBrep* body, const EdgeKey& key)
{
    if (body)
    {
        SmTArray<SmEdge*> edges;
        const auto data = mesh(body, &edges);
        for (auto value : edge_refs(edges, face_metadata(body, data)))
        {
            if (value.is_none()) continue;
            const auto ref = py::cast<py::dict>(value);
            if (ref["faces"].cast<EdgeKey>() == key)
            {
                const auto points = ref["points"].cast<std::array<Point, 2>>();
                return {points[0], unit(sub(points[1], points[0]))};
            }
        }
    }
    throw std::runtime_error("The straight edge is missing or ambiguous. Select the edge again.");
}

Axis local_line(const Frame& f, const PlaneLine& points)
{
    const auto a = world(f, points[0][0], points[0][1]);
    const auto b = world(f, points[1][0], points[1][1]);
    return {a, unit(sub(b, a))};
}

Axis resolve_axis(const py::dict& feature, bool linear, const Frame& f,
                  const py::dict& frames, SmBrep* body)
{
    const char* field = linear ? "direction_ref" : "axis_ref";
    if (!feature.contains(field))
        return linear ? Axis{f.o, f.n()} : local_line(f, feature["axis"].cast<PlaneLine>());
    const auto ref = feature[field].cast<py::dict>();
    const auto kind = ref["kind"].cast<std::string>();
    if (kind == "isolated")
    {
        const auto origin = ref["o"].cast<Point>();
        if (!std::isfinite(dot(origin, origin))) throw std::runtime_error("Invalid isolated axis origin.");
        return {origin, unit(ref["d"].cast<Point>())};
    }
    if (linear && kind == "normal") return {f.o, f.n()};
    if (kind == "global")
    {
        const auto name = ref["axis"].cast<std::string>();
        if (name == "X") return {{0,0,0}, {1,0,0}};
        if (name == "Y") return {{0,0,0}, {0,1,0}};
        if (name == "Z") return {{0,0,0}, {0,0,1}};
    }
    if (linear && (kind == "plane" || kind == "face"))
    {
        const auto plane = resolve_frame(ref, body);
        return {plane.o, plane.n()};
    }
    if (kind == "edge")
        return resolve_edge(body, ref["faces"].cast<EdgeKey>());
    if (kind == "line" || kind == "sketch_axis")
    {
        const auto ref_frame = sketch_frame(frames, ref["sketch_id"]);
        return local_line(ref_frame, ref["points"].cast<PlaneLine>());
    }
    throw std::runtime_error("Select a valid direction or axis.");
}

// Exact extrema of the projection, including points in the interior of
// circular arcs. Used both to test a revolution and to bound a linear cut.
std::pair<double, double> profile_range(const Frame& f, const py::list& entities,
                                        Point origin, Point n)
{
    const double offset = dot(sub(f.o, origin), n);
    const double u = dot(n, f.u), v = dot(n, f.v), scale = std::hypot(u, v);
    auto distance = [&](PlanePoint p) { return offset + p[0]*u + p[1]*v; };
    double low = std::numeric_limits<double>::infinity(), high = -low;
    auto include = [&](double d) {
        low = std::min(low, d);
        high = std::max(high, d);
    };
    for (auto value : entities)
    {
        const auto e = py::cast<py::dict>(value);
        const auto kind = e["kind"].cast<std::string>();
        if (kind == "circle" || kind == "arc")
        {
            const auto center = distance(e["center"].cast<PlanePoint>());
            const auto radius = e["radius"].cast<double>();
            if (kind == "circle")
            {
                include(center-radius*scale);
                include(center+radius*scale);
                continue;
            }
            const double start = e["start"].cast<double>(), end = e["end"].cast<double>();
            const double theta = std::atan2(v, u);
            for (double t : {start, end}) include(center + radius*scale*std::cos(t-theta));
            for (double t : {theta, theta+kPi})
                if (t + 2*kPi*std::ceil((start-t)/(2*kPi)) <= end)
                    include(center + radius*scale*std::cos(t-theta));
        }
        else
            for (auto p : e["points"].cast<std::vector<PlanePoint>>()) include(distance(p));
    }
    if (!std::isfinite(low) || !std::isfinite(high))
        throw std::runtime_error("Draw a valid closed profile.");
    return {low, high};
}

// The signed speed through the sketch plane changes sign at the projected
// axis. Test curve extrema there, but sweep about the original 3D line.
bool check_rotation(const Axis& axis, const Frame& f, const py::list& entities)
{
    const auto side = cross(f.n(), axis.d);
    if (dot(side, side) <= kAngleTol*kAngleTol)
        throw std::runtime_error("The rotation axis cannot be normal to the sketch plane.");
    const auto [low, high] = profile_range(f, entities, axis.o, unit(side));
    const bool off_plane = std::abs(dot(axis.d, f.n())) > kAngleTol ||
        std::abs(dot(sub(axis.o, f.o), f.n())) > kDistanceTol;
    if (low < -kDistanceTol && high > kDistanceTol)
        throw std::runtime_error("The profile must stay on one side of the projected rotation axis.");
    if (off_plane && low <= kDistanceTol && high >= -kDistanceTol)
        throw std::runtime_error("Keep the profile clear of the projected axis for an out-of-plane revolution.");
    return off_plane;
}

double through_length(SmBrep* body, const Frame& f, Point direction)
{
    SmPoint3d low, high;
    check(SmApiBrepBoundingBox(body, TRUE, low, high), "SmApiBrepBoundingBox");
    // Intersect the advancing profile plane with all box corners. Projection
    // on direction alone underestimates the travel for oblique cuts.
    const double normal_speed = dot(f.n(), direction);
    double distance = 0;
    for (int mask = 0; mask < 8; ++mask)
    {
        Point p{mask & 1 ? high.x : low.x, mask & 2 ? high.y : low.y, mask & 4 ? high.z : low.z};
        distance = std::max(distance, dot(sub(p, f.o), f.n()) / normal_speed);
    }
    return distance + 1.;
}
