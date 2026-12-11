#include "NativeDrag.h"

#import <Cocoa/Cocoa.h>

// The class name is global to the whole host process: keep it specific to this plug-in.
@interface NebulaPlusFileDragSource_1 : NSObject <NSDraggingSource>
@property (nonatomic, retain) NSView* pressedView;  // the web view, which saw the mouse go down
@property (nonatomic) NSPoint pressedAt;           // in window coordinates
@end

@implementation NebulaPlusFileDragSource_1

- (NSDragOperation) draggingSession: (NSDraggingSession*) session
    sourceOperationMaskForDraggingContext: (NSDraggingContext) context
{
    juce::ignoreUnused (session, context);
    return NSDragOperationCopy;  // never move: the preset folders are read-only
}

- (void) draggingSession: (NSDraggingSession*) session
            endedAtPoint: (NSPoint) screenPoint
               operation: (NSDragOperation) operation
{
    juce::ignoreUnused (session, screenPoint, operation);

    // The drag swallowed the mouse-up: give one to the web view, or it would believe the
    // button is still down.
    if (NSView* view = self.pressedView)
    {
        if (NSWindow* window = [view window])
        {
            NSEvent* up = [NSEvent mouseEventWithType: NSEventTypeLeftMouseUp
                                             location: self.pressedAt
                                        modifierFlags: 0
                                            timestamp: [[NSProcessInfo processInfo] systemUptime]
                                         windowNumber: [window windowNumber]
                                              context: nil
                                          eventNumber: 0
                                           clickCount: 1
                                             pressure: 0.0f];
            [view mouseUp: up];
        }
    }

    self.pressedView = nil;
}

@end

namespace nebula
{

bool startFileDrag (juce::Component& source, const juce::File& file, juce::String& reason)
{
    if (! file.exists())
    {
        reason = "file not found";
        return false;
    }

    auto* view = (NSView*) source.getWindowHandle();
    NSWindow* window = [view window];

    if (view == nil || window == nil)
    {
        reason = "no window";
        return false;
    }

    if (([NSEvent pressedMouseButtons] & 1) == 0)
    {
        reason = "mouse button already released";
        return false;
    }

    // AppKit wants the mouse event that starts the drag. The page's message arrives after
    // it, so the window's current event may be another one: then make a drag event here.
    NSEvent* event = [window currentEvent];
    const auto type = event != nil ? [event type] : NSEventTypeApplicationDefined;
    const bool usable = type == NSEventTypeLeftMouseDown || type == NSEventTypeLeftMouseDragged;
    const NSPoint location = [window mouseLocationOutsideOfEventStream];

    if (! usable)
        event = [NSEvent mouseEventWithType: NSEventTypeLeftMouseDragged
                                   location: location
                              modifierFlags: 0
                                  timestamp: [[NSProcessInfo processInfo] systemUptime]
                               windowNumber: [window windowNumber]
                                    context: nil
                                eventNumber: 0
                                 clickCount: 1
                                   pressure: 1.0f];

    static NebulaPlusFileDragSource_1* dragSource = [[NebulaPlusFileDragSource_1 alloc] init];  // lives as long as the plug-in
    NSView* content = [window contentView];
    dragSource.pressedView = [content hitTest: [[content superview] convertPoint: location fromView: nil]];
    dragSource.pressedAt = location;

    NSString* path = [NSString stringWithUTF8String: file.getFullPathName().toRawUTF8()];
    NSDraggingItem* item = [[[NSDraggingItem alloc] initWithPasteboardWriter: [NSURL fileURLWithPath: path]] autorelease];
    const NSPoint inView = [view convertPoint: location fromView: nil];
    [item setDraggingFrame: NSMakeRect (inView.x - 16.0, inView.y - 16.0, 32.0, 32.0)
                  contents: [[NSWorkspace sharedWorkspace] iconForFile: path]];

    @try
    {
        NSDraggingSession* session = [view beginDraggingSessionWithItems: @[ item ] event: event source: dragSource];

        if (session == nil)
        {
            reason = "AppKit refused the drag";
            return false;
        }

        session.animatesToStartingPositionsOnCancelOrFail = YES;
        reason = usable ? "started from the window's event" : "started from a made-up drag event";
        return true;
    }
    @catch (NSException* exception)
    {
        reason = "AppKit exception: " + juce::String::fromUTF8 ([[exception reason] UTF8String]);
        dragSource.pressedView = nil;
        return false;
    }
}

} // namespace nebula
