/* SPDX-License-Identifier: Apache-2.0 */
/*
 * NAT-01: a read through a null pointer, which the kernel reports as SIGSEGV with code
 * SEGV_MAPERR at fault address 0. The pointer is a volatile global, so the compiler cannot prove
 * it is null, and the build passes -fno-delete-null-pointer-checks, so the load cannot become a
 * trap instruction (SIGILL or SIGTRAP).
 */
#include <jni.h>
#include <stddef.h>

int *volatile nat01_target = NULL;

JNIEXPORT jint JNICALL
Java_dev_bombarda_dummy_NativeCrash_nativeReadTarget(JNIEnv *env, jclass type) {
    (void) env;
    (void) type;
    return *(volatile int *) nat01_target;
}
