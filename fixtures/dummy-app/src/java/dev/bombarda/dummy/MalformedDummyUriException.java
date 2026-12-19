// SPDX-License-Identifier: Apache-2.0
package dev.bombarda.dummy;

/** INT-05: the exception class of the app thrown on a malformed import URI. */
public class MalformedDummyUriException extends RuntimeException {
    public MalformedDummyUriException(String message) {
        super(message);
    }
}
