// SMLib's single-BRep API takes a file name. Keep the path private to the
// worker, including when the input bytes come from a saved part.
class SolidFile
{
    std::filesystem::path path;

public:
    SolidFile()
    {
        const auto directory = std::filesystem::temp_directory_path();
#ifdef _WIN32
        // Wide paths match TCHAR in the Windows SMLib build. Create atomically
        // and close the handle before the file-based kernel reopens it.
        std::random_device random;
        for (int i = 0; i < 16; ++i)
        {
            path = directory / (L"watcad-solid-" + std::to_wstring(random()) + L"-" + std::to_wstring(random()));
            int fd = -1;
            const auto error = _wsopen_s(&fd, path.c_str(), _O_CREAT | _O_EXCL | _O_BINARY | _O_RDWR,
                                         _SH_DENYRW, _S_IREAD | _S_IWRITE);
            if (!error) { _close(fd); return; }
            if (error != EEXIST) break;
        }
        throw std::runtime_error("Cannot create a temporary solid file.");
#else
        auto name = (directory / "watcad-solid-XXXXXX").string();
        const int fd = mkstemp(name.data());
        if (fd == -1) throw std::runtime_error("Cannot create a temporary solid file.");
        close(fd);
        path = std::move(name);
#endif
    }
    SolidFile(const SolidFile&) = delete;
    SolidFile& operator=(const SolidFile&) = delete;
    ~SolidFile()
    {
        std::error_code ignored;
        std::filesystem::remove(path, ignored);
    }
    const std::filesystem::path& name() const { return path; }
};

constexpr size_t kMaxSolidBytes = 64 * 1024 * 1024;

// A split face can have the same old feature and role on either side of a
// cut. Use actual incident faces to transfer edge and vertex appearances.
template<class T>
py::object exported_roles(const T* item, size_t minimum)
{
    SmTArray<SmFace*> faces;
    item->GetFaces(faces);
    std::vector<ULONG> roles;
    for (auto* face : faces) roles.push_back(face->GetUserIndex1());
    std::sort(roles.begin(), roles.end());
    if (roles.size() < minimum || std::adjacent_find(roles.begin(), roles.end()) != roles.end())
        return py::none();
    return py::cast(roles);
}

py::dict export_solid(SmBrep* body, const SmTArray<SmEdge*>& edges, const std::vector<SmVertex*>& vertices)
{
    // The single-BRep format omits SM_AI_TAG but persists UserIndex1.
    // Number the faces in the same source order as face_metadata.
    SmTArray<SmFace*> faces;
    check(SmApiGetFaces(body, faces), "SmApiGetFaces");
    // A later ShapeSet preview can export a retained measurement body.
    // Restore its original face indices even on an I/O or conversion failure.
    struct SavedIndices {
        SmTArray<SmFace*>& faces;
        std::vector<ULONG> values;
        ~SavedIndices()
        {
            for (ULONG i = 0; i < values.size(); ++i)
                faces[i]->SetUserIndex1(values[i]);
        }
    } saved{faces, {}};
    std::vector<Id> roles;
    for (ULONG i = 0; i < faces.GetSize(); ++i)
    {
        saved.values.push_back(faces[i]->GetUserIndex1());
        faces[i]->SetUserIndex1(i + 1);
        roles.push_back(i + 1);
    }
    py::list edge_roles, point_roles;
    for (const auto* edge : edges)
        edge_roles.append(edge->IsSeam() ? py::none() : exported_roles(edge, 2));
    for (const auto* vertex : vertices)
        point_roles.append(exported_roles(vertex, 3));

    SolidFile file;
    check(SmApiWriteBrepToFile(body, file.name().c_str(), TRUE), "SmApiWriteBrepToFile");
    std::ifstream input(file.name(), std::ios::binary | std::ios::ate);
    const auto size = input.tellg();
    if (size <= 0 || size > static_cast<std::streamoff>(kMaxSolidBytes))
        throw std::runtime_error("Cannot copy the result solid. Check its size and available disk space.");
    std::string data(static_cast<size_t>(size), '\0');
    if (!input.seekg(0).read(data.data(), size))
        throw std::runtime_error("Cannot read the exported solid.");
#ifdef _WIN32
    // The kernel writes in text mode. Canonicalize its newlines before
    // hashing so the saved payload has the same ASCII format everywhere.
    size_t length = 0;
    for (size_t i = 0; i < data.size(); ++i)
        if (data[i] != '\r' || i + 1 == data.size() || data[i+1] != '\n')
            data[length++] = data[i];
    data.resize(length);
#endif
    py::dict result;
    result["data"] = py::bytes(data);
    result["roles"] = roles;
    result["edge_roles"] = edge_roles;
    result["point_roles"] = point_roles;
    return result;
}

BrepOwner import_solid(Id feature, const std::string& data)
{
    const auto header = "Version " + std::to_string(SM_CURRENT_DATABASE_VERSION)
                      + "\nHealer Version " + std::to_string(SM_HEALER_VERSION) + "\n//Brep Starts\n";
    if (data.size() > kMaxSolidBytes || data.compare(0, header.size(), header) != 0
        || data.find("\n//Face Data\n") == std::string::npos || data.find('\0') != std::string::npos)
        throw std::runtime_error("Invalid or unsupported result solid data.");
    SolidFile file;
    std::ofstream output(file.name(), std::ios::binary);
    output.write(data.data(), data.size());
    output.close();
    if (!output) throw std::runtime_error("Cannot write the temporary solid file.");
    auto body = read_brep(file.name());
    SmTArray<SmFace*> faces;
    check(SmApiGetFaces(body.get(), faces), "SmApiGetFaces");
    std::set<ULONG> roles;
    for (auto* face : faces)
    {
        const auto role = face->GetUserIndex1();
        if (role == 0 || role > faces.GetSize() || !roles.insert(role).second)
            throw std::runtime_error("Missing or ambiguous result solid face.");
        // ShapeSet extracts read the persisted UserIndex1 directly.
        if (feature) set_source_key(face, {feature, static_cast<Id>(role)});
    }
    return body;
}
