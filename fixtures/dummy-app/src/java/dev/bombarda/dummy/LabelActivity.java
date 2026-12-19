// SPDX-License-Identifier: Apache-2.0
package dev.bombarda.dummy;

import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;

/**
 * INT-02: casts the raw value of the extra "label" to String, so an extra of another type
 * throws a ClassCastException. A missing extra shows a default label and does not crash.
 */
public class LabelActivity extends Activity {
    static final String EXTRA_LABEL = "label";

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Bundle extras = getIntent().getExtras();
        String label = extras == null ? null : (String) rawExtra(extras, EXTRA_LABEL);
        TextView view = new TextView(this);
        view.setText(label == null ? "No label" : "Label: " + label);
        setContentView(view);
    }

    @SuppressWarnings("deprecation")
    static Object rawExtra(Bundle extras, String key) {
        return extras.get(key);
    }
}
