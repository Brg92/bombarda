// SPDX-License-Identifier: Apache-2.0
package dev.bombarda.dummy;

import android.app.Activity;
import android.net.Uri;
import android.os.Bundle;
import android.widget.TextView;

/**
 * INT-05: parses dummy://import/key=value/... and throws MalformedDummyUriException on a path
 * segment without "=". Without data, or without segments, it does not crash.
 */
public class ImportActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Uri data = getIntent().getData();
        if (data == null) {
            finish();
            return;
        }
        StringBuilder text = new StringBuilder("Imported:");
        for (String segment : data.getPathSegments()) {
            int equals = segment.indexOf('=');
            if (equals <= 0) {
                throw new MalformedDummyUriException(
                        "INT-05: path segment without key=value: " + segment);
            }
            text.append('\n').append(segment, 0, equals).append(" = ")
                    .append(segment.substring(equals + 1));
        }
        TextView view = new TextView(this);
        view.setText(text);
        setContentView(view);
    }
}
