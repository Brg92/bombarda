// SPDX-License-Identifier: Apache-2.0
package dev.bombarda.dummy;

import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;

/** INT-01: trusts the String extra "name"; started without it, it throws a NullPointerException. */
public class ProfileActivity extends Activity {
    static final String EXTRA_NAME = "name";

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        String name = getIntent().getStringExtra(EXTRA_NAME);
        TextView view = new TextView(this);
        view.setText("Profile of " + name.trim());
        setContentView(view);
    }
}
