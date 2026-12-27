/* For size_after_a_projector.py: Xorg's dummy driver cannot lose a display. Loaded into xfsettingsd, this says that DUMMY1
 * is not connected while /tmp/unplugged is there. Everything else is the server's own answer. */
#define _GNU_SOURCE
#include <X11/extensions/Xrandr.h>
#include <dlfcn.h>
#include <string.h>
#include <unistd.h>

XRROutputInfo *
XRRGetOutputInfo (Display *display, XRRScreenResources *resources, RROutput output)
{
    static XRROutputInfo *(*real) (Display *, XRRScreenResources *, RROutput);
    XRROutputInfo *info;

    if (real == NULL)
        *(void **) &real = dlsym (RTLD_NEXT, "XRRGetOutputInfo");
    info = real (display, resources, output);
    if (info != NULL && strcmp (info->name, "DUMMY1") == 0 && access ("/tmp/unplugged", F_OK) == 0)
        info->connection = RR_Disconnected;
    return info;
}
