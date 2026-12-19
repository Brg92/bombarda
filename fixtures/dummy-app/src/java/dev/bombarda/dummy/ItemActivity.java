// SPDX-License-Identifier: Apache-2.0
package dev.bombarda.dummy;

import android.app.Activity;
import android.net.Uri;
import android.os.Bundle;
import android.widget.TextView;

/**
 * DL-01 and DL-02: the deep link dummy://item/{id}. A non-numeric id throws a
 * NumberFormatException, a missing segment an IndexOutOfBoundsException. Without data it does
 * not crash.
 */
public class ItemActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Uri data = getIntent().getData();
        if (data == null) {
            finish();
            return;
        }
        String id = data.getPathSegments().get(0);
        long item = Long.parseLong(id);
        TextView view = new TextView(this);
        view.setText("Item " + item);
        setContentView(view);
    }
}
