#pragma once

#include <atomic>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <unordered_map>
#include <vector>

namespace watcad
{
using Id = std::int64_t;

// SmTagAttribute stores C longs. Native tags are transient and never form
// part of a document's saved identity. Zero always means "unassigned".
#if defined(WATCAD_FORCE_NARROW_TAGS) && WATCAD_FORCE_NARROW_TAGS
constexpr bool narrow_tags = true;
#else
constexpr bool narrow_tags = sizeof(long) < sizeof(Id);
#endif

class TagTable
{
    // A retained BRep must never decode against another generation's table.
    // Tag generations and token indices both fit the LLP64 kernel ABI.
    static long next_generation()
    {
        static std::atomic<std::int64_t> next{1};
        const auto value = next.fetch_add(1, std::memory_order_relaxed);
        if (value > std::numeric_limits<std::int32_t>::max())
            throw std::runtime_error("Native generation limit reached. Restart the modeling process.");
        return static_cast<long>(value);
    }

    const long generation_ = next_generation();
    std::unordered_map<Id, long> tokens;
    std::vector<Id> values;
    const std::int32_t capacity;

public:
    explicit TagTable(std::int32_t limit = std::numeric_limits<std::int32_t>::max()) : capacity(limit) {}
    TagTable(const TagTable&) = delete;
    TagTable& operator=(const TagTable&) = delete;
    long generation() const { return generation_; }

    long encode(Id id)
    {
        if (id < 0) throw std::runtime_error("Negative native identifier.");
        if (id == 0) return 0;
        const auto found = tokens.find(id);
        if (found != tokens.end()) return found->second;
        if (capacity <= 0 || values.size() >= static_cast<std::size_t>(capacity))
            throw std::runtime_error("Native tag table exhausted.");
        const auto token = static_cast<long>(values.size() + 1);
        values.push_back(id);
        tokens.emplace(id, token);
        return token;
    }

    Id decode(long token, long generation) const
    {
        if (generation != generation_ || token < 0 || static_cast<std::size_t>(token) > values.size())
            throw std::runtime_error("Unknown native tag or stale generation.");
        return token == 0 ? 0 : values[static_cast<std::size_t>(token) - 1];
    }
};
} // namespace watcad
