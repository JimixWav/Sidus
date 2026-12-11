#include "PluginEditor.h"

#include "Log.h"
#include "NativeDrag.h"

namespace sidus
{

namespace
{
juce::String mimeType (const juce::File& file)
{
    const auto extension = file.getFileExtension().toLowerCase();

    if (extension == ".html") return "text/html";
    if (extension == ".js")   return "text/javascript";
    if (extension == ".css")  return "text/css";
    if (extension == ".json") return "application/json";
    if (extension == ".svg")  return "image/svg+xml";
    if (extension == ".png")  return "image/png";
    return "application/octet-stream";
}

juce::var object (std::initializer_list<std::pair<const char*, juce::var>> properties)
{
    auto* result = new juce::DynamicObject();

    for (const auto& [name, value] : properties)
        result->setProperty (name, value);

    return juce::var (result);
}

int presetArgument (const juce::Array<juce::var>& args)
{
    return args.isEmpty() ? 0 : (int) args[0];
}
} // namespace

SidusEditor::SidusEditor (SidusProcessor& p)
    : AudioProcessorEditor (p), owner (p), web (options())
{
    addAndMakeVisible (web);
    setResizable (true, true);
    setResizeLimits (640, 440, 2400, 1600);
    setSize (1100, 720);
    web.goToURL (juce::WebBrowserComponent::getResourceProviderRoot());
    log ("window opened");
}

SidusEditor::~SidusEditor()
{
    log ("window closed");
}

void SidusEditor::resized()
{
    web.setBounds (getLocalBounds());
}

juce::var SidusEditor::describe (int presetId) const
{
    const auto info = owner.library.find (presetId);

    if (! info)
        return {};

    return object ({ { "id", info->id },
                     { "name", info->name },
                     { "plugin", info->plugin },
                     { "path", info->path },
                     { "hasRender", owner.paths.render (info->plugin, info->id).existsAsFile() } });
}

std::optional<juce::WebBrowserComponent::Resource> SidusEditor::provide (const juce::String& url) const
{
    const auto root = owner.paths.ui();
    const auto relative = url.upToFirstOccurrenceOf ("?", false, false).trimCharactersAtStart ("/");

    // The map exported by sidus.mapdata, read again each time the page asks.
    const auto file = relative == "data/map.json" ? owner.paths.map()
                                                   : root.getChildFile (relative.isEmpty() ? "index.html" : relative);

    // Otherwise only the files of plugin/ui/, whatever the page asks for.
    if ((file != owner.paths.map() && ! file.isAChildOf (root)) || ! file.existsAsFile())
    {
        log ("page asked for a missing file: " + url);
        return std::nullopt;
    }

    juce::MemoryBlock block;

    if (! file.loadFileAsData (block))
        return std::nullopt;

    const auto* bytes = static_cast<const std::byte*> (block.getData());
    return juce::WebBrowserComponent::Resource { std::vector<std::byte> (bytes, bytes + block.getSize()), mimeType (file) };
}

juce::WebBrowserComponent::Options SidusEditor::options()
{
    using juce::WebBrowserComponent;

    return WebBrowserComponent::Options {}
        .withNativeIntegrationEnabled()
        .withKeepPageLoadedWhenBrowserIsHidden()
        .withResourceProvider ([this] (const juce::String& url) { return provide (url); })
        .withNativeFunction ("status", [this] (Args, Done done)
        {
            done (object ({ { "sampleRate", owner.hostSampleRate() },
                            { "blocks", (juce::int64) owner.blocksProcessed() },
                            { "playing", owner.playingPreset() },
                            { "volume", owner.getVolumeDb() } }));
        })
        .withNativeFunction ("preset", [this] (Args args, Done done)
        {
            done (describe (presetArgument (args)));
        })
        .withNativeFunction ("play", [this] (Args args, Done done)
        {
            done (owner.preview (presetArgument (args)));
        })
        .withNativeFunction ("stop", [this] (Args, Done done)
        {
            owner.stopPreview();
            done ({});
        })
        .withNativeFunction ("setVolume", [this] (Args args, Done done)
        {
            if (! args.isEmpty())
                owner.setVolumeDb ((float) (double) args[0]);
            done (owner.getVolumeDb());
        })
        .withNativeFunction ("startDrag", [this] (Args args, Done done)
        {
            const auto info = owner.library.find (presetArgument (args));
            juce::String reason = "unknown preset";
            const auto started = info && startFileDrag (*this, juce::File (info->path), reason);
            log ("drag " + (info ? info->name : juce::String (presetArgument (args))) + ": " + (started ? "ok, " : "failed, ") + reason);
            done (object ({ { "ok", started }, { "reason", reason } }));
        })
        .withNativeFunction ("reveal", [this] (Args args, Done done)
        {
            const auto info = owner.library.find (presetArgument (args));

            if (info)
                juce::File (info->path).revealToUser();
            done (info.has_value());
        })
        .withNativeFunction ("favourites", [this] (Args, Done done)
        {
            juce::Array<juce::var> ids;

            for (auto id : owner.favourites.load())
                ids.add (id);
            done (ids);
        })
        .withNativeFunction ("setFavourite", [this] (Args args, Done done)
        {
            const auto changed = owner.favourites.set (presetArgument (args), args.size() > 1 && (bool) args[1]);

            if (! changed)
            {
                log ("favourites: cannot write " + owner.paths.favourites().getFullPathName());
                done ({});
                return;
            }

            juce::Array<juce::var> ids;

            for (auto id : *changed)
                ids.add (id);
            done (ids);
        })
        .withNativeFunction ("refreshStatus", [this] (Args, Done done)
        {
            done (owner.refresh.status());
        })
        .withNativeFunction ("refresh", [this] (Args args, Done done)
        {
            const auto reorganise = args.size() > 0 && (bool) args[0];
            const auto confirmed = args.size() > 1 && (bool) args[1];
            const auto reason = owner.refresh.start (reorganise, confirmed);
            log (reason.isEmpty() ? juce::String ("refresh started") + (reorganise ? ", reorganise" : "") + (confirmed ? ", confirmed" : "")
                                  : "refresh not started: " + reason);
            done (object ({ { "ok", reason.isEmpty() }, { "reason", reason } }));
        })
        .withNativeFunction ("stopRefresh", [this] (Args, Done done)
        {
            const auto stopped = owner.refresh.stop();
            log (stopped ? "refresh asked to stop" : "no refresh to stop");
            done (stopped);
        })
        .withNativeFunction ("log", [] (Args args, Done done)
        {
            log ("page: " + args[0].toString());
            done ({});
        })
        .withNativeFunction ("loadUiState", [this] (Args, Done done)
        {
            done (owner.getUiState());
        })
        .withNativeFunction ("saveUiState", [this] (Args args, Done done)
        {
            owner.setUiState (args[0].toString());
            done ({});
        });
}

} // namespace sidus
