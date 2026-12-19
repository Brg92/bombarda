// SPDX-License-Identifier: Apache-2.0
package dev.bombarda.dummy;

/**
 * NAT-01: a null dereference in native code. The library is loaded only when the button is
 * pressed, so a device without a matching ABI still starts the app.
 */
final class NativeCrash {
    private NativeCrash() {}

    static void trigger() {
        System.loadLibrary("dummy");
        nativeReadTarget();
    }

    private static native int nativeReadTarget();
}
