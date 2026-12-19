// SPDX-License-Identifier: Apache-2.0
package dev.bombarda.dummy;

import android.app.Service;
import android.content.Intent;
import android.os.IBinder;
import android.util.Log;

/**
 * INT-04: reads the action of its start intent without a null check, so a start without an
 * action throws a NullPointerException. Any action is accepted and the service stops at once.
 * Android 16 still restarts it once for the unfinished start: two crashes per trigger (ADR-0046).
 */
public class SyncService extends Service {
    static final String ACTION_SYNC = "dev.bombarda.dummy.action.SYNC";

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent.getAction();
        if (action.equals(ACTION_SYNC)) {
            Log.i(DummyApplication.TAG, "INT-04: sync requested");
        } else {
            Log.i(DummyApplication.TAG, "INT-04: action ignored: " + action);
        }
        stopSelf(startId);
        return START_NOT_STICKY;
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
