// SPDX-License-Identifier: Apache-2.0
package dev.bombarda.dummy;

import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;

/**
 * CTRL-01: reads the extras of INT-01 and INT-02 and validates them, showing an error instead of
 * crashing. Any crash reported here is a false positive.
 */
public class SafeProfileActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Bundle extras = getIntent().getExtras();
        Object name = extra(extras, ProfileActivity.EXTRA_NAME);
        Object label = extra(extras, LabelActivity.EXTRA_LABEL);
        StringBuilder text = new StringBuilder();
        if (name instanceof String && !((String) name).trim().isEmpty()) {
            text.append("Profile of ").append(((String) name).trim());
        } else {
            text.append("Error: the extra \"name\" must be a non-empty string");
        }
        if (label != null && !(label instanceof String)) {
            text.append("\nError: the extra \"label\" must be a string");
        } else if (label != null) {
            text.append("\nLabel: ").append(label);
        }
        TextView view = new TextView(this);
        view.setText(text);
        setContentView(view);
    }

    private static Object extra(Bundle extras, String key) {
        return extras == null ? null : LabelActivity.rawExtra(extras, key);
    }
}
