// One table for all Bodies in this evaluation, including Boolean operands.
// Python callbacks may re-enter the evaluator. Restore the enclosing scope
// even if the inner operation throws. A MeasureContext owns its table as
// long as it owns the corresponding BReps.
using watcad::Id;
using watcad::TagTable;
using FaceKey = std::array<Id, 2>;

class TagScope
{
    inline static thread_local TagTable* active = nullptr;
    TagTable* previous = active;

public:
    explicit TagScope(TagTable& table) { active = &table; }
    ~TagScope() { active = previous; }
    TagScope(const TagScope&) = delete;
    TagScope& operator=(const TagScope&) = delete;

    static TagTable& current()
    {
        if (!active) throw std::runtime_error("Missing native tag context.");
        return *active;
    }
};

// SMLib's sweep can create tags of its own and changes PrimaryOrdinal.
// The unused third-ID fields distinguish our tokens from the kernel's tags.
constexpr long kWatcadTagType = 0x574154;

FaceKey source_key(const SmFace* face)
{
    const auto* tag = static_cast<const SmTagAttribute*>(face->FindAttribute(SM_AI_TAG));
    if (!tag || tag->m_lThirdIDType != kWatcadTagType) return {};
    if constexpr (watcad::narrow_tags)
    {
        const auto& ids = TagScope::current();
        return {ids.decode(tag->m_lPrimaryID, tag->m_lThirdID),
                ids.decode(tag->m_lSecondaryID, tag->m_lThirdID)};
    }
    return {tag->m_lPrimaryID, tag->m_lSecondaryID};
}

void set_source_key(SmFace* face, FaceKey key)
{
    long generation = 0;
    if constexpr (watcad::narrow_tags)
    {
        auto& ids = TagScope::current();
        generation = ids.generation();
        for (auto& id : key) id = ids.encode(id);
    }
    if (auto* old = face->FindAttribute(SM_AI_TAG)) face->RemoveAttribute(old);
    face->AddAttribute(new (*face->GetContext()) SmTagAttribute(
        SM_AI_TAG, static_cast<long>(key[0]), 0, SM_TI_ORDINAL, static_cast<long>(key[1]),
        0, kWatcadTagType, generation));
}

// Preserve the original profile entity/segment layout without overflowing
// on a malformed or out-of-range profile.
Id wall_role(Id entity, std::size_t segment = 0)
{
    if (entity < 0 || segment >= 1000 ||
        entity > (std::numeric_limits<Id>::max() - 100 - static_cast<Id>(segment)) / 1000)
        throw std::runtime_error("Profile wall identifier out of range.");
    return 100 + entity * 1000 + static_cast<Id>(segment);
}
