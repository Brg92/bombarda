// SPDX-License-Identifier: Apache-2.0
package dev.bombarda.dummy;

import android.app.Activity;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;

/**
 * The launcher: one button per catalog entry that blind navigation has to find. None of these
 * entries has an exported trigger, so the intent fuzzer cannot reach them.
 */
public class MainActivity extends Activity {
    private static final String FLOOD_TAG = "DummyFlood";
    private static final int FLOOD_THREADS = 4;
    private static final long FLOOD_HEAD_START_MS = 500;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.activity_main);
        findViewById(R.id.anr_01).setOnClickListener(view -> blockMainThread());
        findViewById(R.id.nat_01).setOnClickListener(view -> NativeCrash.trigger());
        findViewById(R.id.flood_01).setOnClickListener(view -> floodThenCrash());
    }

    /** ANR-01: the main thread sleeps 10 s; the README says which input events raise the ANR. */
    private static void blockMainThread() {
        Log.i(DummyApplication.TAG, "ANR-01: blocking the main thread for 10 s");
        SystemClock.sleep(10_000);
    }

    /**
     * FLOOD-01: threads of this process write log lines without pause, then the main thread
     * throws. The stack trace may be lost in the flood; the system still records the crash.
     */
    private static void floodThenCrash() {
        for (int index = 0; index < FLOOD_THREADS; index++) {
            int thread = index;
            Thread writer = new Thread(() -> {
                long line = 0;
                while (true) {
                    Log.i(FLOOD_TAG, "FLOOD-01 thread " + thread + " line " + line++);
                }
            }, "flood-" + index);
            writer.setDaemon(true);
            writer.start();
        }
        new Handler(Looper.getMainLooper()).postDelayed(() -> {
            throw new IllegalStateException("FLOOD-01: uncaught exception during a log flood");
        }, FLOOD_HEAD_START_MS);
    }
}
