// Included inside bridge.cpp's private namespace. No native handles escape.
Point add(Point a, Point b) { for (int i = 0; i < 3; ++i) a[i] += b[i]; return a; }
Point sub(Point a, Point b) { for (int i = 0; i < 3; ++i) a[i] -= b[i]; return a; }
Point mul(Point a, double s) { for (double& v : a) v *= s; return a; }
double dot(Point a, Point b) { return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]; }
Point cross(Point a, Point b) { return {a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]}; }
Point unit(Point a) { const double s = std::sqrt(dot(a,a)); if (!std::isfinite(s) || s < 1e-12) throw std::runtime_error("Invalid axis."); return mul(a,1/s); }
SmPoint3d pt(Point p) { return {p[0],p[1],p[2]}; }
SmVector3d vec(Point p) { return {p[0],p[1],p[2]}; }
struct Frame { Point o,u,v; Point n() const { return cross(u,v); } };
Point world(const Frame& f, double x, double y) { return add(f.o,add(mul(f.u,x),mul(f.v,y))); }
py::dict frame_dict(const Frame& f) { py::dict d; d["o"]=f.o; d["u"]=f.u; d["v"]=f.v; return d; }
Frame read_frame(const py::dict& f)
{
    return {f["o"].cast<Point>(), f["u"].cast<Point>(), f["v"].cast<Point>()};
}

Frame plane_frame(Point p, Point n)
{
    n=unit(n); const Point seed=std::abs(n[0])<.9 ? Point{1,0,0}:Point{0,1,0};
    const Point u=unit(sub(seed,mul(n,dot(seed,n))));
    return {mul(n,dot(p,n)),u,cross(n,u)};
}

py::list face_metadata(SmBrep* body, const py::dict& data)
{
    SmTArray<SmFace*> faces; check(SmApiGetFaces(body,faces),"SmApiGetFaces");
    const auto ids=data["triangle_face_ids"].cast<std::vector<int>>();
    const auto normals=data["face_normals"].cast<std::vector<Point>>();
    py::list result;
    for (ULONG i=0;i<faces.GetSize();++i)
    {
        auto* face=faces[i]; py::dict item; item["index"]=i;
        auto* tag=static_cast<SmTagAttribute*>(face->FindAttribute(SM_AI_TAG));
        item["feature"]=tag ? tag->m_lPrimaryID : 0;
        item["role"]=tag ? tag->m_lSecondaryID : 0;
        SmPoint3d p; SmVector3d normal;
        const bool planar=bool(face->GetSurface()->IsPlanar(1e-6,&p,&normal));
        item["planar"]=planar;
        if (planar)
        {
            Point n=xyz(normal);
            for (size_t j=0;j<ids.size();++j) if(ids[j]==static_cast<int>(i)) { n=normals[j]; break; }
            item["frame"]=frame_dict(plane_frame(xyz(p),n));
        }
        result.append(item);
    }
    return result;
}

Frame resolve_frame(const py::dict& support, SmBrep* body)
{
    if (support.contains("isolated"))
    {
        const auto f = read_frame(support["isolated"].cast<py::dict>());
        if (!std::isfinite(dot(f.o, f.o) + dot(f.u, f.u) + dot(f.v, f.v)) ||
            std::abs(dot(f.u, f.u)-1.) > 1e-6 || std::abs(dot(f.v, f.v)-1.) > 1e-6 ||
            std::abs(dot(f.u, f.v)) > 1e-6)
            throw std::runtime_error("Invalid isolated sketch plane.");
        return f;
    }
    if (support.contains("plane"))
    {
        const auto name=support["plane"].cast<std::string>();
        if(name=="XY") return {{0,0,0},{1,0,0},{0,1,0}};
        if(name=="YZ") return {{0,0,0},{0,1,0},{0,0,1}};
        if(name=="ZX") return {{0,0,0},{0,0,1},{1,0,0}};
        throw std::runtime_error("Unknown reference plane.");
    }
    if (!body) throw std::runtime_error("Sketch support is missing. Select its face again.");
    const long source=support["feature"].cast<long>(), role=support["role"].cast<long>();
    if (source <= 0 || role <= 0)
        throw std::runtime_error("The reference face is missing or ambiguous. Select its face again.");
    auto metadata=face_metadata(body,mesh(body));
    py::dict match; int count=0;
    for (auto value:metadata)
    {
        auto face=py::cast<py::dict>(value);
        if(face["feature"].cast<long>()==source && face["role"].cast<long>()==role)
        {
            if(!face["planar"].cast<bool>()) throw std::runtime_error("Select a planar face for the sketch.");
            match=face["frame"].cast<py::dict>(); ++count;
        }
    }
    if(count!=1) throw std::runtime_error("Sketch support is missing or ambiguous. Select its face again.");
    return read_frame(match);
}

#include "references.inc"
#include "topology.inc"

Point rotate_vector(Point v, Point axis, double angle)
{
    const double c = std::cos(angle), s = std::sin(angle);
    return add(add(mul(v, c), mul(cross(axis, v), s)), mul(axis, dot(axis, v)*(1.-c)));
}

void tag_face(SmBrep* tool, SmFace* face, long feature, long role, long copy_index)
{
    // One feature owns all copies. Preserve both the profile role and
    // the angular ordinal so references survive changes to the count.
    if (copy_index && role > 0)
    {
        if (role > (std::numeric_limits<long>::max() >> 9))
            throw std::runtime_error("Pattern face identifier out of range.");
        role = (role << 9) | copy_index;
    }
    if(auto* old=face->FindAttribute(SM_AI_TAG)) face->RemoveAttribute(old);
    face->AddAttribute(new(*tool->GetContext()) SmTagAttribute(SM_AI_TAG,feature,0,SM_TI_ORDINAL,role));
}

#include "limits.inc"

// Tag semantic cap/edge roles before Boolean operations. SMLib copies tags on
// topology copy/split. Resolving a split role requires exactly one face.
void tag_tool(SmBrep* tool, long feature, const Frame& f, const py::list& entities,
              bool linear, const Axis& axis, double extent, long copy_index)
{
    const double radians = extent*kPi/180.;
    const bool capped = linear || extent < 359.99999;
    const Point end_normal = linear ? f.n() : rotate_vector(f.n(), axis.d, radians);
    const Point end_origin = linear ? add(f.o, mul(axis.d, extent)) :
        add(axis.o, rotate_vector(sub(f.o, axis.o), axis.d, radians));
    auto metadata=face_metadata(tool,mesh(tool));
    SmTArray<SmFace*> faces; check(SmApiGetFaces(tool,faces),"SmApiGetFaces");
    for (ULONG i=0;i<faces.GetSize();++i)
    {
        auto item=metadata[i].cast<py::dict>(); long role=0;
        if(item["planar"].cast<bool>())
        {
            const auto frame=item["frame"].cast<py::dict>();
            const Point p=frame["o"].cast<Point>();
            const Point n=cross(frame["u"].cast<Point>(),frame["v"].cast<Point>());
            auto same_plane = [&](Point origin, Point normal) {
                const Point tilt = cross(n, normal);
                return dot(tilt, tilt) <= kAngleTol*kAngleTol && std::abs(dot(sub(p, origin), n)) < kDistanceTol;
            };
            const bool start = capped && same_plane(f.o, f.n());
            const bool end = capped && same_plane(end_origin, end_normal);
            if (start && end && !linear)
                role = half_turn_cap(faces[i], f, axis, entities);
            else if (start || end)
                role = start == end ? 0 : start ? 1 : 2;
            else
            {
                // Planar walls are identified by their stable profile entity
                // and edge ordinal, not by a tessellator's face enumeration.
                for(auto value:entities)
                {
                    auto e=py::cast<py::dict>(value);
                    const auto curveKind=e["kind"].cast<std::string>();
                    if(curveKind=="circle" || curveKind=="arc") continue;
                    auto points=e["points"].cast<std::vector<std::array<double,2>>>();
                    const size_t count=curveKind=="line" ? 1:points.size();
                    for(size_t j=0;j<count;++j)
                    {
                        const auto a=world(f,points[j][0],points[j][1]);
                        const auto b=world(f,points[(j+1)%points.size()][0],points[(j+1)%points.size()][1]);
                        if(std::abs(dot(sub(a,p),n))<1e-5 && std::abs(dot(sub(b,p),n))<1e-5)
                            role=100+e["id"].cast<long>()*1000+static_cast<long>(j);
                    }
                }
            }
        }
        else
            role = curved_wall_role(faces[i], f, entities);
        tag_face(tool, faces[i], feature, role, copy_index);
    }
}

#include "dressup.inc"
#include "solid.inc"
#include "boolean.inc"
#include "measure.inc"

// Resolve against the intermediate solid immediately before the pattern,
// including edits of the referenced feature earlier in this same rebuild.
Axis pattern_center(SmBrep* body, const std::string& kind, const std::vector<FaceKey>& roles)
{
    if (!body) throw std::runtime_error("The pattern axis has no solid.");
    py::dict item;
    int matches = 0;
    if (kind == "face" && roles.size() == 1)
    {
        SmTArray<SmFace*> faces;
        check(SmApiGetFaces(body, faces), "Reading pattern faces");
        for (auto* face : faces)
        {
            const auto* tag = static_cast<SmTagAttribute*>(face->FindAttribute(SM_AI_TAG));
            if (!tag || FaceKey{tag->m_lPrimaryID, tag->m_lSecondaryID} != roles.front()) continue;
            ++matches;
            metrology::curved_face(face->GetSurface(), item);
            if (item["kind"].cast<std::string>() != "cylinder")
                throw std::runtime_error("Select a cylindrical face.");
        }
    }
    else if (roles.size() == 2 && (kind == "circle" || kind == "arc"))
    {
        SmTArray<SmEdge*> edges;
        check(SmApiGetEdges(body, edges), "Reading pattern edges");
        for (auto* edge : edges)
        {
            if (incident_roles(edge) != roles) continue;
            auto candidate = metrology::edge_item(edge, py::none());
            if (candidate["kind"].cast<std::string>() == kind)
            {
                item = candidate;
                ++matches;
            }
        }
    }
    if (matches != 1 || !item.contains("center"))
        throw std::runtime_error("The circular edge or cylindrical face is missing or ambiguous.");
    auto direction = unit(item[kind == "face" ? "axis" : "normal"].cast<Point>());
    // A geometric axis has no inherent orientation. Use a deterministic sign.
    const auto largest = std::max_element(direction.begin(), direction.end(),
        [](double a, double b) { return std::abs(a) < std::abs(b); });
    if (*largest < 0) direction = mul(direction, -1.);
    return {item["center"].cast<Point>(), direction};
}

// SMLib may keep any contributor's tag when it merges coincident planar
// faces. Resolve ownership from the *trimmed* geometry, independently of
// face iteration order. A shared supporting plane alone is insufficient:
// two disjoint copies of the same cap must retain different identities.
void bind_pattern_planes(SmBrep* result, SmBrep* original, const Axis& axis,
                         const std::vector<double>& angles, const std::vector<size_t>& redundant,
                         long id, const std::map<FaceKey, long>& roles)
{
    struct Source { SmFace* face; Point origin, normal; FaceKey key; SmExtent3d bounds; };
    SmTArray<SmFace*> inputs, outputs;
    original->GetFaces(inputs);
    result->GetFaces(outputs);
    std::vector<Source> sources;
    SmPoint3d origin;
    SmVector3d normal;
    for (auto* face : inputs)
    {
        const auto key = source_key(face);
        if (!roles.count(key) || !face->GetSurface()->IsPlanar(1e-7, &origin, &normal)) continue;
        SmExtent3d bounds;
        check(face->CalculateBoundingBox(bounds), "Reading pattern face limits");
        sources.push_back({face, xyz(origin), unit(xyz(normal)), key, bounds});
    }
    std::sort(sources.begin(), sources.end(), [](const Source& a, const Source& b) { return a.key < b.key; });
    auto inside = [](SmFace* face, const SmPoint3d& point) {
        SmPointClassification hit;
        return face->Point3DClassify(point, SmZoneTol3d(kDistanceTol), TRUE, hit) == SM_SUCCESS &&
               hit.GetPointClass() == SM_PC_FACE;
    };
    for (auto* face : outputs)
    {
        if (!face->GetSurface()->IsPlanar(1e-7, &origin, &normal)) continue;
        const auto n = unit(xyz(normal));
        // An inward offset from each trimmed edge gives witnesses from
        // different parts of a merged face, even for non-convex contours.
        std::vector<Point> probes;
        SmTArray<SmEdge*> edges;
        face->GetEdges(edges);
        for (auto* edge : edges)
        {
            if (!edge->GetCurve()) continue;
            const auto span = edge->GetInterval();
            const double t = .5 * (span.GetMin() + span.GetMax());
            SmPoint3d point;
            SmVector3d tangent;
            if (edge->GetCurve()->EvaluatePoint(t, point) != SM_SUCCESS ||
                SmApiEdgeTangent(edge, t, tangent) != SM_SUCCESS) continue;
            const auto delta = mul(cross(n, xyz(tangent)), 20 * kDistanceTol);
            for (auto probe : {add(xyz(point), delta), sub(xyz(point), delta)})
                if (inside(face, pt(probe))) probes.push_back(probe);
        }
        if (probes.empty()) continue;
        FaceKey owner{};
        // Earlier placements take precedence. Inverse-rotate each probe
        // so all trim tests use the unchanged original BRep.
        for (size_t i = 0; i < angles.size() && !owner[0]; ++i)
        {
            if (std::binary_search(redundant.begin(), redundant.end(), i+1)) continue;
            auto invert = [&](Point p) {
                return add(axis.o, rotate_vector(sub(p, axis.o), axis.d, -angles[i]*kPi/180.));
            };
            const auto direction = rotate_vector(n, axis.d, -angles[i]*kPi/180.);
            const auto plane = invert(xyz(origin));
            for (const auto& source : sources)
            {
                const auto tilt = cross(direction, source.normal);
                if (dot(tilt, tilt) > 1e-14 || std::abs(dot(sub(plane, source.origin), direction)) > 1e-7)
                    continue;
                if (!std::any_of(probes.begin(), probes.end(), [&](Point probe) {
                    const auto point = pt(invert(probe));
                    return !source.bounds.AreDisjoint(SmExtent3d(point), kDistanceTol) &&
                           inside(source.face, point);
                })) continue;
                owner = i ? FaceKey{id, (roles.at(source.key) << 9) | static_cast<long>(i)} : source.key;
                break;
            }
        }
        if (!owner[0] || owner == source_key(face)) continue;
        if (auto* old = face->FindAttribute(SM_AI_TAG)) face->RemoveAttribute(old);
        face->AddAttribute(new(*result->GetContext())
            SmTagAttribute(SM_AI_TAG, owner[0], 0, SM_TI_ORDINAL, owner[1]));
    }
}

// A tool always retains its own exact BRep for editing, later references and export.
class BodyState
{
    BrepOwner body;
    py::dict last_metrics;

public:
    SmBrep* solid() const { return body.get(); }
    py::object bounds() const { return last_metrics["bounds"]; }

    void seed(long id, const py::dict& item)
    {
        if (body) throw std::runtime_error("A result solid must be the first solid in its body.");
        if (id <= 0 || !item.contains("data") || !py::isinstance<py::bytes>(item["data"]))
            throw std::runtime_error("Invalid result solid.");
        body = import_solid(id, item["data"].cast<std::string>());
        last_metrics = validated_material(body.get());
    }

    void combine(const py::dict& feature, SmBrep* tool, py::dict& regions, py::dict& warnings,
                 py::dict& sources, py::dict& role_maps)
    {
        auto result = combine_material(body.get(), tool, feature, regions, warnings, sources, role_maps);
        if (result)
        {
            body = std::move(result);
            last_metrics = validated_material(body.get());
        }
    }

    void dress(const py::dict& feature, const std::set<long>& previous, const std::map<long, long>& ranks)
    {
        if (!body) throw std::runtime_error("Select an edge of an existing solid.");
        dress_solid(body.get(), feature, previous, ranks);
        last_metrics = validated_material(body.get());
    }

    // Repeat the input BRep, including its cavities and disconnected regions.
    // Never rotate the result of the previous union. Every placement is
    // relative to the same geometry at this point in the body's history.
    py::list repeat_solid(const py::dict& feature, const Axis& axis,
                          const std::vector<double>& angles, py::dict& warnings)
    {
        const long id = feature["id"].cast<long>();
        const auto original = copy_solid(body.get());
        // Store a compact role per source (feature, face), leaving nine bits
        // for the angular ordinal. Copies of a history remap the source keys
        // but keep the roles so subsequent operations follow the same faces.
        constexpr long max_role = std::numeric_limits<long>::max() >> 9;
        std::map<FaceKey, long> preserved, roles;
        std::set<long> used;
        if (feature.contains("role_map"))
            for (auto value : feature["role_map"].cast<py::list>())
            {
                auto record = py::cast<py::dict>(value);
                const auto key = record["source"].cast<FaceKey>();
                const auto role = record["role"].cast<long>();
                if (role <= 0 || role > max_role || !preserved.emplace(key, role).second || !used.insert(role).second)
                    throw std::runtime_error("Invalid circular pattern face mapping.");
            }
        std::vector<size_t> redundant;
        for (size_t i = 1; i < angles.size(); ++i)
        {
            try
            {
                auto tool = copy_solid(original.get());
                check(SmApiRotate(tool.get(), vec(axis.o), vec(axis.d), angles[i]), "Rotating current solid");
                SmTArray<SmFace*> faces;
                check(SmApiGetFaces(tool.get(), faces), "Reading pattern faces");
                for (auto* face : faces)
                {
                    const auto key = source_key(face);
                    if (key[0] <= 0 || key[1] <= 0) continue;
                    if (!roles.count(key))
                    {
                        const auto role = preserved.count(key) ? preserved.at(key) :
                            ((boolean_role({key, {}}) & (max_role >> 1)) | ((max_role >> 1) + 1));
                        if (!preserved.count(key) && !used.insert(role).second)
                            throw std::runtime_error("Ambiguous circular pattern face mapping.");
                        roles.emplace(key, role);
                    }
                    const long role = (roles.at(key) << 9) | static_cast<long>(i);
                    face->RemoveAttribute(face->FindAttribute(SM_AI_TAG));
                    face->AddAttribute(new(*tool->GetContext()) SmTagAttribute(SM_AI_TAG,id,0,SM_TI_ORDINAL,role));
                }
                // A symmetric placement can be wholly inside the accumulated
                // solid. Discard the union in that case: even an identical
                // BRep can split a seam and invalidate an existing support.
                auto combined = copy_solid(body.get());
                merge_tool(combined.get(), tool, false);
                auto metrics = validated_material(combined.get());
                const double delta = metrics["volume"].cast<double>() - last_metrics["volume"].cast<double>();
                if (delta < -1e-8) throw std::runtime_error("The union unexpectedly removed material.");
                if (delta <= 1e-8)
                    redundant.push_back(i+1);
                else
                {
                    body = std::move(combined);
                    last_metrics = std::move(metrics);
                }
            }
            catch (const std::exception& e)
            {
                throw std::runtime_error("Instance " + std::to_string(i+1) + ": " + e.what());
            }
        }
        if (!redundant.empty())
        {
            std::string message = "No additional material at ";
            message += redundant.size() == 1 ? "instance " : "instances ";
            for (size_t i=0; i<redundant.size(); ++i)
            {
                if (i) message += ", ";
                const auto first = redundant[i];
                message += std::to_string(first);
                while (i+1 < redundant.size() && redundant[i+1] == redundant[i]+1) ++i;
                if (first != redundant[i]) message += "-" + std::to_string(redundant[i]);
            }
            warnings[py::int_(id)] = message + ". Overlapping material is counted once.";
        }
        if (redundant.size() + 1 < angles.size())
            bind_pattern_planes(body.get(), original.get(), axis, angles, redundant, id, roles);
        py::list result;
        for (const auto& [key, role] : roles)
        {
            py::dict record;
            record["source"] = key;
            record["role"] = role;
            result.append(record);
        }
        return result;
    }

    void apply(const py::dict& feature, Frame f, Axis axis, const LimitPlanes& limits, long copy_index = 0)
    {
        const auto kind=feature["kind"].cast<std::string>();
        const long id=feature["id"].cast<long>();
        const auto sketch=feature["sketch"].cast<py::dict>();
        auto entities=sketch["entities"].cast<py::list>();
        const bool linear = kind == "Pad" || kind == "Pocket";
        const bool cut = kind == "Pocket" || kind == "Groove";
        const bool negative = feature.contains("negative") && feature["negative"].cast<bool>();
        const bool subtract = cut != negative;
        if (subtract && !body) throw std::runtime_error("This tool requires an existing solid.");
        const double sign = feature["reverse"].cast<bool>() ? -1. : 1.;
        double extent = feature[linear ? "length" : "angle"].cast<double>();
        std::array<LinearSpan, 2> spans;
        bool off_plane = false;
        if (linear)
        {
            const double alignment = dot(f.n(), axis.d);
            if (std::abs(alignment) <= kAngleTol)
                throw std::runtime_error("The direction cannot be parallel to the sketch plane.");
            const bool flip = (alignment < 0) != cut;
            axis.d = mul(axis.d, flip ? -sign : sign);
            auto* material = cut && subtract ? body.get() : nullptr;
            for (size_t side = 0; side < 2; ++side)
            {
                if (side && !feature.contains("second_limit")) break;
                const auto data = side ? feature["second_limit"].cast<py::dict>() : feature;
                try
                {
                    spans[side] = linear_span(data, limits[side], material, f, entities,
                                              side ? mul(axis.d, -1.) : axis.d);
                }
                catch (const std::exception& e)
                {
                    throw std::runtime_error(std::string(limit_name(side)) + e.what());
                }
            }
            // Sweep in one pass to avoid a seam on the original sketch plane.
            f.o = sub(f.o, mul(axis.d, spans[1].length));
            extent = spans[0].length + spans[1].length;
        }
        else
        {
            off_plane = check_rotation(axis, f, entities);
            // Negative angles become positive complements in this kernel.
            axis.d = mul(axis.d, sign);
        }
        SmTArray<SmCurve*> curves; std::vector<std::unique_ptr<SmCurve>> owners;
        for(auto entity:entities)
        {
            auto e=py::cast<py::dict>(entity);
            if(e["kind"].cast<std::string>()=="circle")
            {
                auto center=e["center"].cast<std::array<double,2>>();
                const double radius = e["radius"].cast<double>();
                // A single full circle triggers the kernel's analytic torus
                // shortcut, which assumes the axis lies in the circle plane.
                // Exact quarter-arcs preserve the generating curve and force
                // the general rotational sweep for noncoplanar axes.
                const int pieces = off_plane && extent >= 359.99999 && entities.size() == 1 ? 4 : 1;
                for (int i = 0; i < pieces; ++i)
                {
                    SmBSplineCurve* raw = nullptr;
                    const SmPoint3d c(center[0], center[1], 0);
                    if (pieces == 1)
                        check(SmApiCreateCircle(c, radius, raw), "SmApiCreateCircle");
                    else
                        check(SmApiCreateArc(c, radius, i*90., (i+1)*90., raw), "SmApiCreateArc");
                    owners.emplace_back(raw);
                    check(SmApiTransform(raw,SmAxis2Placement(pt(f.o),vec(f.u),vec(f.v))),"SmApiTransform");
                    curves.Add(raw);
                }
            }
            else if(e["kind"].cast<std::string>()=="arc")
            {
                const auto center=e["center"].cast<std::array<double,2>>();
                double start=e["start"].cast<double>(), end=e["end"].cast<double>();
                const bool reverse=e.contains("reverse") && e["reverse"].cast<bool>();
                if(reverse) { const double old=start; start=-end; end=-old; }
                SmBSplineCurve* raw=nullptr;
                check(SmApiCreateArc(SmPoint3d(0,0,0),e["radius"].cast<double>(),start*180/3.14159265358979323846,end*180/3.14159265358979323846,raw),"SmApiCreateArc");
                owners.emplace_back(raw);
                check(SmApiTransform(raw,SmAxis2Placement(pt(world(f,center[0],center[1])),vec(f.u),vec(mul(f.v,reverse ? -1:1)))),"SmApiTransform");
                curves.Add(raw);
            }
            else
            {
                auto points=e["points"].cast<std::vector<std::array<double,2>>>();
                const size_t count=e["kind"].cast<std::string>()=="line" ? 1:points.size();
                for(size_t i=0;i<count;++i)
                {
                    SmLine* raw=nullptr; const auto a=points[i],b=points[(i+1)%points.size()];
                    check(SmApiCreateLineSegment(pt(world(f,a[0],a[1])),pt(world(f,b[0],b[1])),raw),"SmApiCreateLineSegment");
                    owners.emplace_back(raw); curves.Add(raw);
                }
            }
        }
        if(curves.GetSize()==0) throw std::runtime_error("Draw a closed profile before creating a feature.");
        SmBrep* raw = nullptr;
        SmStatus status = linear
            ? SmApiCreateLinearSweep(curves, vec(axis.d), extent, TRUE, raw)
            : SmApiCreateRotationalSweep(curves, pt(axis.o), vec(axis.d), extent, TRUE, raw);
        BrepOwner tool(raw); check(status,"Profile sweep");
        tag_tool(tool.get(), id, f, entities, linear, axis, extent, copy_index);
        for (size_t side = 0; side < 2; ++side)
        {
            if (!spans[side].trim) continue;
            try
            {
                trim_cap(tool.get(), *limits[side], side ? mul(axis.d, -1.) : axis.d, id, side ? 1 : 2, copy_index);
            }
            catch (const std::exception& e)
            {
                throw std::runtime_error(std::string(limit_name(side)) + e.what());
            }
        }
        const double before=body ? last_metrics["volume"].cast<double>():0;
        if(!body) body=std::move(tool);
        else merge_tool(body.get(), tool, subtract);
        last_metrics=validated_material(body.get());
        const double after=last_metrics["volume"].cast<double>();
        if((subtract && after>=before-1e-8) || (!subtract && after<=before+1e-8))
            throw std::runtime_error(subtract ? "The profile removes no material.":"The profile adds no material.");
    }

    static void merge_tool(SmBrep* target, BrepOwner& tool, bool subtract)
    {
        SmBrep* result = nullptr;
        const auto status = subtract ? SmApiBooleanDifference(target, tool.get(), result)
                                     : SmApiBooleanUnion(target, tool.get(), result);
        if (status == SM_SUCCESS) tool.release();
        check(status, "Feature Boolean");
        if (result != target) throw std::runtime_error("Unexpected Boolean ownership.");
    }

    py::dict snapshot(py::dict* exported = nullptr, metrology::Topology* topology = nullptr) const
    {
        py::dict result;
        if (body)
        {
            SmTArray<SmEdge*> edges;
            std::vector<SmVertex*> vertices;
            result["metrics"] = last_metrics;
            result["mesh"] = mesh(body.get(), &edges, &vertices);
            result["faces"] = face_metadata(body.get(), result["mesh"].cast<py::dict>());
            result["edge_refs"] = edge_refs(edges, result["faces"].cast<py::list>());
            result["boundary_refs"] = boundary_refs(edges);
            result["dressup_refs"] = dressup_refs(edges);
            py::list corners;
            for (const auto* vertex : vertices)
                corners.append(py::cast(incident_roles(vertex)));
            result["corner_refs"] = corners;
            if (topology)
                result["measure_items"] = topology->describe(body.get(), edges, result);
            if (exported) *exported = export_solid(body.get(), edges, vertices);
        }
        else
        {
            result["metrics"] = py::none();
            result["mesh"] = py::none();
            result["faces"] = py::list();
            result["edge_refs"] = py::list();
            result["dressup_refs"] = py::list();
        }
        return result;
    }
};

// Keep an immutable generation in the modeling process. Topology borrows
// faces and edges from these exact bodies and must be destroyed first.
class MeasureContext
{
    std::map<long, BodyState> bodies;
    std::map<long, metrology::Topology> topology;
    bool populated = false;

public:
    MeasureContext() = default;
    MeasureContext(const MeasureContext&) = delete;
    MeasureContext& operator=(const MeasureContext&) = delete;
    bool ready() const { return populated; }

    void capture(std::map<long, BodyState>& owners, std::map<long, metrology::Topology>& indices)
    {
        if (populated) throw std::runtime_error("Measurement context already in use.");
        bodies.swap(owners);
        topology.swap(indices);
        populated = true;
    }

    // ShapeSet operations consume exact faces and edge roles. The topology
    // already stores edges in pick order, so no new tessellation is needed.
    py::dict sheet_support(long owner) const
    {
        const auto it = bodies.find(owner);
        if (it == bodies.end() || !it->second.solid())
            throw std::runtime_error("Select a Body containing a solid.");
        return export_solid(it->second.solid(), topology.at(owner).edges, {});
    }

    // Project one batch onto the exact trimmed support of a PartBody boundary.
    std::vector<Point> project_mesh(const std::string& kind, int index,
                                    std::vector<Point> points) const
    {
        const auto& body = topology.at(0);
        metrology::Target target;
        if (kind == "face" && index >= 0 && static_cast<ULONG>(index) < body.faces.GetSize())
            target.face = body.faces[index];
        else if (kind == "edge" && index >= 0 && static_cast<ULONG>(index) < body.edges.GetSize())
            target.edge = body.edges[index];
        else throw py::value_error("Select a valid PartBody face or edge.");
        for (auto& p : points)
        {
            if (!metrology::finite(p)) throw py::value_error("Invalid projection coordinates.");
            p = target.closest(p);
        }
        return points;
    }

    // Keep the final material regions and their shells separate. A void
    // contributes an inner boundary to its solid, never a volume to fill.
    py::dict analysis_surface(long owner, double size_mm) const
    {
        const auto it = bodies.find(owner);
        if (it == bodies.end() || !it->second.solid())
            throw py::value_error("A solid is required for volume meshing.");
        if (!(size_mm > 0.) || !std::isfinite(size_mm))
            throw py::value_error("Mesh size must be finite and positive.");
        auto* solid = it->second.solid();
        const auto& faces = topology.at(owner).faces;
        std::unordered_map<SmFace*, int> indices;
        for (ULONG i = 0; i < faces.GetSize(); ++i) indices.emplace(faces[i], static_cast<int>(i));

        SmTArray<SmRegion*> regions;
        solid->GetRegions(regions);
        py::list materials;
        for (auto* region : regions)
        {
            if (region->IsInfiniteRegion() || region->IsVoid()) continue;
            SmTArray<SmShell*> shells;
            region->GetShells(shells);
            py::list boundaries;
            for (const auto* shell : shells)
            {
                if (!shell->IsClosed()) throw py::value_error("Open shell in the analysis solid.");
                SmTArray<SmFaceuse*> uses;
                shell->GetFaceuses(uses);
                std::vector<int> members;
                for (const auto* use : uses) members.push_back(indices.at(use->GetFace()));
                boundaries.append(py::cast(members));
            }
            py::dict material;
            material["shells"] = boundaries;
            material["volume"] = cell_volume(region);
            materials.append(material);
        }
        SmTessellationParams params;
        params.dMaxEdgeLength = size_mm;
        params.dChordHeightTol = size_mm * .01;
        params.dCurveAngleTolDeg = 10.;
        params.dSurfaceAngleTolDeg = 15.;
        auto result = tessellate(solid, faces, params, SurfaceUse::Analysis);
        result["regions"] = materials;
        return result;
    }

    py::list solve_pairs(const py::object& requests) const
    {
        if (!populated) throw std::runtime_error("No geometry in the measurement context.");
        return metrology::solve_pairs(topology, requests);
    }
};

py::dict evaluate_document(const py::list& features, const py::list& sketches, const py::object& resolve_dressup,
                           const std::vector<long>& export_bodies, const py::object& measure_pairs,
                           MeasureContext* measure_context)
{
    if (measure_context && measure_context->ready())
        throw std::runtime_error("Measurement context already in use.");
    // Rank can differ from ID when editing inside a Boolean's operand subtree.
    // IDs remain unchanged so all external references retain their identity.
    struct Step { py::dict item; bool sketch; };
    std::map<long, Step> history;
    std::map<long, long> ranks;
    auto collect = [&](const py::list& items, bool sketch) {
        for (auto value : items)
        {
            const auto item = py::cast<py::dict>(value);
            const long id = item["id"].cast<long>();
            const long rank = item.contains("_rank") ? item["_rank"].cast<long>() : id;
            if (!ranks.emplace(id, rank).second || !history.emplace(rank, Step{item, sketch}).second)
                throw std::runtime_error("Duplicate document identifiers or history ranks.");
        }
    };
    collect(sketches, true);
    collect(features, false);

    std::map<long, BodyState> bodies;
    struct PatternSeed { py::dict feature; Frame frame; Axis direction; long owner; LimitPlanes limits; };
    std::map<long, PatternSeed> seeds;
    std::map<long, long> feature_owners, sketch_owners;
    py::dict frames, resolved_refs, resolved_limits, input_bounds, regions, warnings, sources, role_maps, pattern_roles;
    auto source = [&](long feature) {
        const auto it = feature_owners.find(feature);
        if (it == feature_owners.end())
            throw std::runtime_error("Choose an earlier feature. The referenced feature is missing or later in history.");
        return bodies.at(it->second).solid();
    };
    std::set<long> deferred;
    for (const auto& [rank, step] : history)
    {
        const auto& item = step.item;
        const auto id = item["id"].cast<long>();
        const auto owner = item.contains("body_id") ? item["body_id"].cast<long>() : 0;
        const auto name = item.contains("name") ? item["name"].cast<std::string>() : std::to_string(id);
        auto& target = bodies[owner];
        auto validation_failure = [&, feature_id = id](const std::string& message) {
            if (deferred.empty() || resolve_dressup.is_none())
                throw std::runtime_error(name + ": " + message);
            // A combined solve must also pass target lookup, curvature,
            // ownership and solid checks before the planner can accept it.
            py::dict detail, result;
            detail["feature_id"] = feature_id;
            detail["stage"] = "validation";
            detail["code"] = 0;
            detail["roles"] = py::list();
            detail["message"] = message;
            result["failure"] = detail;
            return result;
        };
        try
        {
            if (step.sketch)
            {
                const auto support = item["support"].cast<py::dict>();
                auto* solid = support.contains("feature") ? source(support["feature"].cast<long>()) : nullptr;
                frames[py::int_(id)] = frame_dict(resolve_frame(support, solid));
                sketch_owners.emplace(id, owner);
                continue;
            }

            const auto kind = item["kind"].cast<std::string>();
            if (kind == "Add" || kind == "Remove" || kind == "Assemble" || kind == "Intersect"
                || kind == "UnionTrim" || kind == "RemoveLump")
            {
                SmBrep* tool = nullptr;
                if (kind != "RemoveLump")
                {
                    const auto other = item["tool_body_id"].cast<long>();
                    if (owner == other) throw std::runtime_error("Select a different tool body.");
                    tool = bodies[other].solid();
                }
                if (target.solid()) input_bounds[py::int_(id)] = target.bounds();
                target.combine(item, tool, regions, warnings, sources, role_maps);
                feature_owners.emplace(id, owner);
                continue;
            }
            if (kind == "CircularPattern")
            {
                if (!target.solid()) throw std::runtime_error("The pattern needs an earlier solid in this body.");
                const bool current = item["seed_id"].is_none();
                const auto seed_it = current ? seeds.end() : seeds.find(item["seed_id"].cast<long>());
                if (!current && (seed_it == seeds.end() || seed_it->second.owner != owner))
                    throw std::runtime_error("Choose an earlier Pad or Pocket in this body.");
                const auto count = item["instances"].cast<long>();
                const auto angles = item["angles"].cast<std::vector<double>>();
                if (count < 2 || count > 360 || angles.size() != static_cast<size_t>(count) || angles[0] != 0.)
                    throw std::runtime_error("Invalid circular pattern angle or count.");
                const double direction = item["reverse"].cast<bool>() ? -1. : 1.;
                for (long i = 1; i < count; ++i)
                    if (!std::isfinite(angles[i]) || direction * (angles[i]-angles[i-1]) <= 0.
                        || std::abs(angles[i]) >= 360.)
                        throw std::runtime_error("Invalid circular pattern placement.");
                const auto ref = item["axis_ref"].cast<py::dict>();
                const auto type = ref["kind"].cast<std::string>();
                Axis axis;
                if (type == "center_axis")
                {
                    const auto key = ref["target"].cast<py::dict>()["key"].cast<py::list>();
                    const auto roles = key[1].cast<std::vector<FaceKey>>();
                    if (roles.empty()) throw std::runtime_error("Missing circular reference.");
                    auto* solid = source(roles.front()[0]);
                    for (auto role : roles)
                        if (source(role[0]) != solid) throw std::runtime_error("Inconsistent axis reference.");
                    axis = pattern_center(solid, key[0].cast<std::string>(), roles);
                }
                else if (type == "sketch_circle")
                {
                    const auto frame = sketch_frame(frames, ref["sketch_id"]);
                    const auto center = ref["center"].cast<PlanePoint>();
                    axis = {world(frame, center[0], center[1]), frame.n()};
                }
                else
                {
                    SmBrep* solid = nullptr;
                    if (type == "edge")
                    {
                        const auto faces = ref["faces"].cast<EdgeKey>();
                        solid = source(faces[0][0]);
                        if (source(faces[1][0]) != solid)
                            throw std::runtime_error("Inconsistent axis reference.");
                    }
                    axis = resolve_axis(item, false, Frame{}, frames, solid);
                }
                py::dict resolved;
                resolved["o"] = axis.o;
                resolved["d"] = axis.d;
                resolved_refs[py::int_(id)] = resolved;
                input_bounds[py::int_(id)] = target.bounds();
                feature_owners.emplace(id, owner);
                if (current)
                {
                    pattern_roles[py::int_(id)] = target.repeat_solid(item, axis, angles, warnings);
                    continue;
                }
                const auto& seed = seed_it->second;
                auto copy = seed.feature.attr("copy")().cast<py::dict>();
                copy["id"] = id;
                for (long i = 1; i < count; ++i)
                {
                    const auto rotate = [&](Point v) { return rotate_vector(v, axis.d, angles[i]*kPi/180.); };
                    const auto place = [&](Point p) { return add(axis.o, rotate(sub(p, axis.o))); };
                    const Frame f{place(seed.frame.o), rotate(seed.frame.u), rotate(seed.frame.v)};
                    const Axis direction{place(seed.direction.o), rotate(seed.direction.d)};
                    auto limits = seed.limits;
                    for (auto& plane : limits)
                        if (plane) plane = Frame{place(plane->o), rotate(plane->u), rotate(plane->v)};
                    try { target.apply(copy, f, direction, limits, i); }
                    catch (const std::exception& e)
                    {
                        throw std::runtime_error("Instance " + std::to_string(i+1) + ": " + e.what());
                    }
                }
                continue;
            }
            if (kind == "Solid")
            {
                target.seed(id, item);
                feature_owners.emplace(id, owner);
                continue;
            }
            if (kind == "EdgeFillet" || kind == "Chamfer")
            {
                if (target.solid()) input_bounds[py::int_(id)] = target.bounds();
                if (item.contains("defer_to"))
                {
                    // Check each link: no intervening operation or sketch may
                    // observe a deferred solid, even on a different body.
                    const auto next = history.upper_bound(rank);
                    const auto final_rank = ranks.at(item["defer_to"].cast<long>());
                    if (kind != "EdgeFillet" || next == history.end() || next->second.sketch
                        || next->first > final_rank
                        || next->second.item["kind"].cast<std::string>() != kind
                        || next->second.item["body_id"].cast<long>() != owner
                        || next->second.item["radius"].cast<double>() != item["radius"].cast<double>())
                        throw std::runtime_error("Invalid combined fillet sequence.");
                    const auto& following = next->second.item;
                    if (following.contains("defer_to") != (next->first < final_rank)
                        || (next->first < final_rank && ranks.at(following["defer_to"].cast<long>()) != final_rank))
                        throw std::runtime_error("Inconsistent combined fillet destination.");
                    deferred.insert(id);
                }
                else
                {
                    auto prepared = resolve_dressup.is_none() ? item : resolve_dressup(item, target.snapshot()).cast<py::dict>();
                    target.dress(prepared, deferred, ranks);
                    deferred.clear();
                }
                feature_owners.emplace(id, owner);
                continue;
            }
            const auto sid = item["sketch"].cast<py::dict>()["id"].cast<long>();
            if (!sketch_owners.count(sid) || sketch_owners.at(sid) != owner)
                throw std::runtime_error("Choose an earlier profile sketch from this body.");
            const auto f = sketch_frame(frames, py::int_(sid));
            const bool linear = kind == "Pad" || kind == "Pocket";
            const char* field = linear ? "direction_ref" : "axis_ref";
            SmBrep* solid = nullptr;
            if (item.contains(field))
            {
                const auto ref = item[field].cast<py::dict>();
                const auto type = ref["kind"].cast<std::string>();
                if (type == "face")
                    solid = source(ref["feature"].cast<long>());
                else if (type == "edge")
                {
                    const auto faces = ref["faces"].cast<EdgeKey>();
                    solid = source(faces[0][0]);
                    if (solid != source(faces[1][0]))
                        throw std::runtime_error("Both faces of the selected edge must belong to the same body.");
                }
            }
            const auto axis = resolve_axis(item, linear, f, frames, solid);
            // Store the unflipped reference so isolation preserves Reverse.
            py::dict resolved;
            resolved["o"] = axis.o;
            resolved["d"] = axis.d;
            resolved_refs[py::int_(id)] = resolved;
            if (target.solid())
                input_bounds[py::int_(id)] = target.bounds();
            py::dict planes;
            const auto limits = linear ? resolve_limits(item, source, planes) : LimitPlanes{};
            if (!planes.empty()) resolved_limits[py::int_(id)] = planes;
            target.apply(item, f, axis, limits);
            if (linear) seeds.emplace(id, PatternSeed{item, f, axis, owner, limits});
            feature_owners.emplace(id, owner);
        }
        catch (FilletFailure& failure)
        {
            if (resolve_dressup.is_none())
                throw std::runtime_error(name + ": Cannot fillet these edges. Try a smaller radius or change the selection.");
            failure.detail["feature_id"] = id;
            py::dict result;
            result["failure"] = failure.detail;
            return result;
        }
        catch (const py::error_already_set& e)
        {
            // Python validation errors belong in the tool panel, without a traceback.
            if (!e.matches(PyExc_ValueError)) throw;
            return validation_failure(py::str(e.value()).cast<std::string>());
        }
        catch (const std::exception& e)
        {
            return validation_failure(e.what());
        }
    }
    py::dict result, snapshots, exports;
    std::map<long, metrology::Topology> topology;
    std::set<long> requested(export_bodies.begin(), export_bodies.end());
    for (const auto& [owner, body] : bodies)
    {
        const bool requested_solid = body.solid() && requested.erase(owner);
        py::dict payload;
        snapshots[py::int_(owner)] = body.snapshot(requested_solid ? &payload : nullptr, &topology[owner]);
        if (requested_solid) exports[py::int_(owner)] = payload;
    }
    if (!requested.empty()) throw std::runtime_error("The selected body has no solid to copy.");
    result["bodies"] = snapshots;
    result["frames"] = frames;
    result["resolved_refs"] = resolved_refs;
    result["resolved_limits"] = resolved_limits;
    result["input_bounds"] = input_bounds;
    result["boolean_regions"] = regions;
    result["boolean_warnings"] = warnings;
    result["boolean_sources"] = sources;
    result["boolean_role_maps"] = role_maps;
    result["pattern_role_maps"] = pattern_roles;
    if (!export_bodies.empty()) result["exports"] = exports;
    if (PyCallable_Check(measure_pairs.ptr()) || py::len(measure_pairs))
    {
        // Resolve associative references against this exact generation.
        const auto requests = PyCallable_Check(measure_pairs.ptr()) ? measure_pairs(result) : measure_pairs;
        result["measure_pairs"] = metrology::solve_pairs(topology, requests);
    }
    // A failed attempt, including a retryable fillet failure, must never
    // publish partial geometry. Transfer ownership only at the successful exit.
    if (measure_context) measure_context->capture(bodies, topology);
    return result;
}
