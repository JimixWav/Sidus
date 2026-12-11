#include "PreviewPlayer.h"

#include <cmath>

namespace nebula
{

std::atomic<int> Clip::alive { 0 };

std::unique_ptr<Clip> loadClip (const juce::File& file, double hostRate, int presetId,
                                juce::AudioFormatManager& formats)
{
    std::unique_ptr<juce::AudioFormatReader> reader (formats.createReaderFor (file));

    if (reader == nullptr || reader->sampleRate <= 0.0 || hostRate <= 0.0)
        return nullptr;

    const auto length = reader->lengthInSamples;

    if (length <= 0 || length > (juce::int64) (reader->sampleRate * 120.0))  // renders last 7 s
        return nullptr;

    // Zeros after the end: the interpolator reads a little ahead.
    constexpr int tail = 512;
    juce::AudioBuffer<float> raw (2, (int) length + tail);
    raw.clear();

    if (! reader->read (&raw, 0, (int) length, 0, true, true))  // a mono file fills both channels
        return nullptr;

    auto clip = std::make_unique<Clip>();
    clip->sampleRate = hostRate;
    clip->presetId = presetId;

    if (std::abs (reader->sampleRate - hostRate) < 1e-6)
    {
        clip->audio.setSize (2, (int) length);

        for (int ch = 0; ch < 2; ++ch)
            clip->audio.copyFrom (ch, 0, raw, ch, 0, (int) length);

        return clip;
    }

    const auto ratio = reader->sampleRate / hostRate;  // input samples per output sample
    const auto outLength = (int) std::ceil ((double) length / ratio);
    const auto latency = (int) std::ceil (juce::WindowedSincInterpolator::getBaseLatency() / ratio);
    juce::AudioBuffer<float> converted (1, outLength + latency);
    clip->audio.setSize (2, outLength);

    for (int ch = 0; ch < 2; ++ch)
    {
        juce::WindowedSincInterpolator interpolator;
        interpolator.process (ratio, raw.getReadPointer (ch), converted.getWritePointer (0), outLength + latency);
        clip->audio.copyFrom (ch, 0, converted, 0, latency, outLength);  // keep the timing of the file
    }

    return clip;
}

PreviewPlayer::~PreviewPlayer()
{
    delete incoming.exchange (nullptr);
    delete current.clip;
    delete fading.clip;
    collectGarbage();
}

void PreviewPlayer::play (std::unique_ptr<Clip> clip)
{
    if (clip == nullptr)
        return;

    stopRequested.store (false);
    delete incoming.exchange (clip.release());  // a clip the audio thread never took is ours
}

void PreviewPlayer::stop()
{
    delete incoming.exchange (nullptr);
    stopRequested.store (true);
}

void PreviewPlayer::collectGarbage()
{
    retiredFifo.read (retiredFifo.getNumReady()).forEach ([this] (int index)
    {
        delete retired[(size_t) index];
        retired[(size_t) index] = nullptr;
    });
}

void PreviewPlayer::retire (Voice& voice)
{
    // Never full: a new clip is only taken when there is room for every clip in the voices.
    if (voice.clip != nullptr)
    {
        auto scope = retiredFifo.write (1);
        jassert (scope.blockSize1 == 1);
        scope.forEach ([this, &voice] (int index) { retired[(size_t) index] = voice.clip; });
    }

    voice = {};
}

void PreviewPlayer::silence()
{
    retire (current);
    retire (fading);

    if (retiredFifo.getFreeSpace() >= 1)
        if (auto* dropped = incoming.exchange (nullptr))
        {
            Voice voice;
            voice.clip = dropped;
            retire (voice);
        }

    playing.store (0);
}

void PreviewPlayer::render (juce::AudioBuffer<float>& buffer, int start, int count, float gain)
{
    const auto rate = hostRate.load();
    const auto fadeOut = juce::jmax (1, (int) (rate * fadeOutSeconds));

    auto beginFadeOut = [this, fadeOut]
    {
        if (current.clip == nullptr)
            return;

        retire (fading);
        fading = current;
        fading.fadingOut = true;
        fading.fadeLength = fadeOut;
        fading.fade = fadeOut;
        current = {};
    };

    if (stopRequested.exchange (false))
        beginFadeOut();

    // Room for every clip that could need retiring: the new one and both voices.
    if (incoming.load() != nullptr && retiredFifo.getFreeSpace() >= 3)
    {
        if (auto* next = incoming.exchange (nullptr))
        {
            Voice voice;
            voice.clip = next;

            if (std::abs (next->sampleRate - rate) > 1e-6)
            {
                retire (voice);  // made before the host changed its rate
            }
            else
            {
                beginFadeOut();
                voice.fadeLength = juce::jmax (1, (int) (rate * fadeInSeconds));
                voice.fade = voice.fadeLength;
                current = voice;
            }
        }
    }

    mix (fading, buffer, start, count, gain);
    mix (current, buffer, start, count, gain);
    playing.store (current.clip != nullptr ? current.clip->presetId : 0);
}

void PreviewPlayer::mix (Voice& voice, juce::AudioBuffer<float>& buffer, int start, int count, float gain)
{
    if (voice.clip == nullptr)
        return;

    const auto& audio = voice.clip->audio;
    const auto available = audio.getNumSamples() - voice.position;
    const auto channels = buffer.getNumChannels();
    const auto* left = audio.getReadPointer (0, voice.position);
    const auto* right = audio.getReadPointer (1, voice.position);
    auto* outLeft = channels > 0 ? buffer.getWritePointer (0, start) : nullptr;
    auto* outRight = channels > 1 ? buffer.getWritePointer (1, start) : nullptr;
    auto done = false;
    int i = 0;

    for (; i < juce::jmin (count, available); ++i)
    {
        auto envelope = 1.0f;

        if (voice.fade > 0)
        {
            const auto t = (float) voice.fade / (float) voice.fadeLength;
            envelope = voice.fadingOut ? t : 1.0f - t;
            --voice.fade;
        }
        else if (voice.fadingOut)
        {
            done = true;
            break;
        }

        const auto g = gain * envelope;

        if (outRight != nullptr)
        {
            outLeft[i] += left[i] * g;
            outRight[i] += right[i] * g;
        }
        else if (outLeft != nullptr)
        {
            outLeft[i] += 0.5f * (left[i] + right[i]) * g;
        }
    }

    voice.position += i;

    if (done || voice.position >= audio.getNumSamples())
        retire (voice);
}

} // namespace nebula
