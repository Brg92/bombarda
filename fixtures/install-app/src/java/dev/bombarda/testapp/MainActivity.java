// SPDX-License-Identifier: Apache-2.0
package dev.bombarda.testapp;

import android.app.Activity;
import android.os.Bundle;
import android.widget.EditText;

/** One focused, empty text field: what the tests of the device driver need. */
public class MainActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        // This drawable exists only in density folders: without a density split the app
        // crashes here, as an incomplete install does.
        getResources().getDrawable(R.drawable.dot, getTheme());
        EditText input = new EditText(this);
        input.setSingleLine();
        input.setHint(R.string.hint);
        setContentView(input);
        input.requestFocus();
    }
}
