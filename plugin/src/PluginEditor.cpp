#include "PluginEditor.h"

#include <BinaryData.h>

#include "Edition.h"
#include "Language.h"
#include "Log.h"
#include "NativeDrag.h"

namespace sidus
{

namespace
{
juce::String mimeType (const juce::String& name)
{
    const auto extension = name.fromLastOccurrenceOf (".", true, false).toLowerCase();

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
    : AudioProcessorEditor (p), owner (p),
      language (Language::pick (juce::PluginHostType().isFruityLoops(), Language::flSettings(), juce::SystemStats::getDisplayLanguage())),
      web (options())
{
    sidus::log ("language " + language + " (host " + juce::PluginHostType().getHostDescription() + ", Mac " + juce::SystemStats::getDisplayLanguage() + ")");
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
    auto relative = url.upToFirstOccurrenceOf ("?", false, false).trimCharactersAtStart ("/");

    if (relative.isEmpty())
        relative = "index.html";

    const auto resource = [] (const void* data, size_t size, const juce::String& name)
    {
        const auto* bytes = static_cast<const std::byte*> (data);
        return juce::WebBrowserComponent::Resource { std::vector<std::byte> (bytes, bytes + size), mimeType (name) };
    };

    // The map exported by sidus.mapdata, read again each time the page asks.
    if (relative == "data/map.json")
    {
        juce::MemoryBlock block;

        if (! owner.paths.map().loadFileAsData (block))
            return std::nullopt;  // no map yet: the page shows the first launch
        return resource (block.getData(), block.getSize(), relative);
    }

    // Otherwise only the files of plugin/ui/, built into the plug-in.
    for (int i = 0; i < BinaryData::namedResourceListSize; ++i)
    {
        if (relative == BinaryData::getNamedResourceOriginalFilename (BinaryData::namedResourceList[i]))
        {
            int size = 0;
            const auto* data = BinaryData::getNamedResource (BinaryData::namedResourceList[i], size);
            return resource (data, (size_t) size, relative);
        }
    }

    log ("page asked for a missing file: " + url);
    return std::nullopt;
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
        .withNativeFunction ("copyName", [this] (Args args, Done done)
        {
            // Vital takes no dropped file (NOTES.md, 2026-12-12): the user pastes the name in the
            // search of its preset browser instead, which lists the files by name.
            const auto info = owner.library.find (presetArgument (args));
            const auto name = info ? juce::File (info->path).getFileNameWithoutExtension() : juce::String();

            if (name.isNotEmpty())
                juce::SystemClipboard::copyTextToClipboard (name);
            log ("copy name " + (name.isNotEmpty() ? name : "failed, unknown preset"));
            done (name);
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
            auto options = Refresh::options (reorganise, confirmed);

            if (Edition::installed)
                options.addArray (owner.setup.synthOptions());  // a synth installed or removed since is seen
            const auto reason = owner.refresh.start (options);
            log (reason.isEmpty() ? juce::String ("refresh started") + (reorganise ? ", reorganise" : "") + (confirmed ? ", confirmed" : "")
                                  : "refresh not started: " + reason);
            done (object ({ { "ok", reason.isEmpty() }, { "reason", reason } }));
        })
        .withNativeFunction ("language", [this] (Args, Done done)
        {
            done (language);
        })
        .withNativeFunction ("setupStatus", [this] (Args args, Done done)
        {
            const auto chosen = args.isEmpty() ? juce::String() : args[0].toString();
            done (owner.setup.describe (juce::File::isAbsolutePath (chosen) ? juce::File (chosen) : juce::File()));
        })
        .withNativeFunction ("chooseFolder", [this] (Args args, Done done)
        {
            const auto from = args.isEmpty() || ! juce::File::isAbsolutePath (args[0].toString()) ? juce::File ("/Library/Audio/Presets")
                                                                                                 : juce::File (args[0].toString());
            chooser = std::make_unique<juce::FileChooser> (language == "fr" ? "Dossier des presets Serum 2" : "Serum 2 preset folder", from);
            chooser->launchAsync (juce::FileBrowserComponent::openMode | juce::FileBrowserComponent::canSelectDirectories,
                                  [done] (const juce::FileChooser& c) { done (c.getResult() == juce::File() ? juce::String() : c.getResult().getFullPathName()); });
        })
        .withNativeFunction ("setup", [this] (Args args, Done done)
        {
            // The first launch: the Python side if needed, then the whole map.
            const auto chosen = args.isEmpty() ? juce::String() : args[0].toString();
            const auto presets = juce::File::isAbsolutePath (chosen) ? juce::File (chosen) : juce::File();
            juce::String reason;

            if (Edition::installed && ! owner.setup.canBuild (presets))
                reason = "no synth with presets";
            else
                reason = owner.refresh.start (owner.setup.options (presets));

            log (reason.isEmpty() ? "first launch started, presets " + chosen : "first launch not started: " + reason);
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
