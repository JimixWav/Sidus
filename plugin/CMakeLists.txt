# Sidus plug-in: the sound map inside FL Studio.
# Build with `.venv/bin/python scripts/plugin.py build` (CMake and Ninja live in .venv/).

cmake_minimum_required(VERSION 3.22)
project(SIDUS VERSION 0.1.0 LANGUAGES C CXX OBJCXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_OSX_ARCHITECTURES arm64 CACHE STRING "" FORCE)
set(CMAKE_OSX_DEPLOYMENT_TARGET 12.0 CACHE STRING "" FORCE)

add_subdirectory(../third_party/JUCE JUCE EXCLUDE_FROM_ALL)

# The plug-in reads the project's data/ and plugin/ui/ folders at run time: a personal
# build, the path is compiled in (phase 7 will make it a setting).
get_filename_component(SIDUS_HOME "${CMAKE_CURRENT_SOURCE_DIR}/.." REALPATH)

set(SIDUS_CORE_SOURCES
    src/Favourites.cpp
    src/PreviewPlayer.cpp
    src/PresetLibrary.cpp
    src/Refresh.cpp)

juce_add_plugin(Sidus
    PRODUCT_NAME "Sidus"
    COMPANY_NAME "Sidus"
    BUNDLE_ID "local.sidus.plugin"
    PLUGIN_MANUFACTURER_CODE Sids
    PLUGIN_CODE Smap
    FORMATS VST3
    IS_SYNTH TRUE
    NEEDS_MIDI_INPUT TRUE
    NEEDS_MIDI_OUTPUT FALSE
    EDITOR_WANTS_KEYBOARD_FOCUS TRUE
    VST3_CATEGORIES Instrument Tools
    NEEDS_WEB_BROWSER TRUE
    NEEDS_CURL FALSE
    COPY_PLUGIN_AFTER_BUILD FALSE)  # installed by scripts/plugin.py, never by the build

target_sources(Sidus PRIVATE
    ${SIDUS_CORE_SOURCES}
    src/PluginProcessor.cpp
    src/PluginEditor.cpp
    src/NativeDrag.mm)

target_compile_definitions(Sidus PUBLIC
    SIDUS_HOME="${SIDUS_HOME}"
    JUCE_WEB_BROWSER=1
    JUCE_USE_CURL=0
    JUCE_VST3_CAN_REPLACE_VST2=0
    JUCE_USE_FLAC=1)

target_link_libraries(Sidus
    PRIVATE
        juce::juce_audio_utils
        juce::juce_gui_extra
        sqlite3
    PUBLIC
        juce::juce_recommended_config_flags
        juce::juce_recommended_warning_flags)

# Unit tests of the parts that do not need a host: `scripts/plugin.py test`.
juce_add_console_app(SidusTests PRODUCT_NAME "SidusTests")
target_sources(SidusTests PRIVATE ${SIDUS_CORE_SOURCES} tests/main.cpp)
target_include_directories(SidusTests PRIVATE src)
target_compile_definitions(SidusTests PRIVATE
    JUCE_WEB_BROWSER=0
    JUCE_USE_CURL=0
    JUCE_USE_FLAC=1
    JUCE_STANDALONE_APPLICATION=1)
target_link_libraries(SidusTests
    PRIVATE
        juce::juce_audio_formats
        juce::juce_audio_basics
        juce::juce_core
        sqlite3
    PUBLIC
        juce::juce_recommended_config_flags
        juce::juce_recommended_warning_flags)
