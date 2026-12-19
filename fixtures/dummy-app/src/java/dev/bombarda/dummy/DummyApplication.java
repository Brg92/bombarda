// SPDX-License-Identifier: Apache-2.0
package dev.bombarda.dummy;

import android.app.Application;
import android.os.StrictMode;
import android.util.Log;
import java.io.File;

/**
 * LOW-01 and LOW-02: two non-fatal signals logged at every start of the process, whichever
 * component starts it. Neither may ever crash the app.
 */
public class DummyApplication extends Application {
    static final String TAG = "Dummy";

    @Override
    public void onCreate() {
        super.onCreate();
        logCaughtException();
        readDiskOnMainThread();
    }

    /** LOW-01: an exception that is caught and logged at error level under the app's tag. */
    private static void logCaughtException() {
        try {
            loadSettings();
        } catch (IllegalStateException e) {
            Log.e(TAG, "LOW-01: settings not loaded, using defaults", e);
        }
    }

    private static void loadSettings() {
        throw new IllegalStateException("LOW-01: no settings stored yet");
    }

    /**
     * LOW-02: one disk read on the main thread under a StrictMode policy that logs it. The
     * previous policy is restored at once, so reads by the framework add no other reports. The
     * path is resolved before the policy is set: getFilesDir() reads the disk too.
     */
    private void readDiskOnMainThread() {
        File settings = new File(getFilesDir(), "low-02.txt");
        StrictMode.ThreadPolicy previous = StrictMode.getThreadPolicy();
        StrictMode.setThreadPolicy(
                new StrictMode.ThreadPolicy.Builder().detectDiskReads().penaltyLog().build());
        try {
            boolean stored = settings.exists();
            Log.i(TAG, "LOW-02: settings file present: " + stored);
        } finally {
            StrictMode.setThreadPolicy(previous);
        }
    }
}
