#include "PresetLibrary.h"

#include <sqlite3.h>

namespace nebula
{

std::optional<PresetInfo> PresetLibrary::find (int presetId) const
{
    if (! file.existsAsFile())
        return std::nullopt;

    // Read only, and never creates the file: the plug-in must not write to the database.
    const auto uri = "file:" + juce::URL::addEscapeChars (file.getFullPathName(), false, false) + "?mode=ro";
    sqlite3* db = nullptr;

    if (sqlite3_open_v2 (uri.toRawUTF8(), &db, SQLITE_OPEN_READONLY | SQLITE_OPEN_URI, nullptr) != SQLITE_OK)
    {
        sqlite3_close (db);
        return std::nullopt;
    }

    sqlite3_busy_timeout (db, 2000);
    std::optional<PresetInfo> result;
    sqlite3_stmt* statement = nullptr;

    if (sqlite3_prepare_v2 (db, "SELECT plugin, name, path FROM presets WHERE id = ?", -1, &statement, nullptr) == SQLITE_OK)
    {
        sqlite3_bind_int (statement, 1, presetId);

        if (sqlite3_step (statement) == SQLITE_ROW)
        {
            auto text = [statement] (int column)
            {
                return juce::String::fromUTF8 (reinterpret_cast<const char*> (sqlite3_column_text (statement, column)));
            };
            result = PresetInfo { presetId, text (0), text (1), text (2) };
        }
    }

    sqlite3_finalize (statement);
    sqlite3_close (db);
    return result;
}

} // namespace nebula
