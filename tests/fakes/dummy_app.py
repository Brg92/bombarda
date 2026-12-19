# SPDX-License-Identifier: Apache-2.0
"""What the static mapper (ADR-0047) reports for the dummy app, written by hand.

The source is `fixtures/dummy-app/src/AndroidManifest.xml`: package `dev.bombarda.dummy`, the
launcher `MainActivity`, the four exported activities without a filter, `ImportActivity` and
`ItemActivity` with a `VIEW` filter on `dummy://import` and `dummy://item`, and `SyncService`
with the action `dev.bombarda.dummy.action.SYNC`.
"""

from bombarda.domain.app_metadata import AppMetadata, EntryPoint
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import ComponentKind, ComponentName
from bombarda.domain.ui_stack import UiStack

PACKAGE = PackageName("dev.bombarda.dummy")
VIEW = "android.intent.action.VIEW"
SYNC = "dev.bombarda.dummy.action.SYNC"


def component(name: str, kind: ComponentKind = ComponentKind.ACTIVITY) -> ComponentName:
    return ComponentName(PACKAGE, f"{PACKAGE.value}.{name}", kind)


MAIN = component("MainActivity")
PROFILE = component("ProfileActivity")
LABEL = component("LabelActivity")
SAFE_PROFILE = component("SafeProfileActivity")
IMPORT = component("ImportActivity")
ITEM = component("ItemActivity")
SYNC_SERVICE = component("SyncService", ComponentKind.SERVICE)

DUMMY_APP = AppMetadata(
    package=PACKAGE,
    version_name="1.0",
    version_code=1,
    target_api_level=35,
    debuggable=True,
    entry_points=(
        EntryPoint(IMPORT, True, actions=(VIEW,), deep_links=("dummy://import",)),
        EntryPoint(ITEM, True, actions=(VIEW,), deep_links=("dummy://item",)),
        EntryPoint(LABEL, True),
        EntryPoint(MAIN, True, actions=("android.intent.action.MAIN",)),
        EntryPoint(PROFILE, True),
        EntryPoint(SAFE_PROFILE, True),
        EntryPoint(SYNC_SERVICE, True, actions=(SYNC,)),
    ),
    permissions=(),
    ui_stacks=frozenset({UiStack.VIEWS}),
    native_libraries=("libdummy.so",),
    namespaces=("dev.bombarda.dummy",),
)
