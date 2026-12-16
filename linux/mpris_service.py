import gi
from gi.repository import Gio, GLib

MPRIS_XML = """
<node>
  <interface name="org.mpris.MediaPlayer2">
    <method name="Raise"/>
    <method name="Quit"/>
    <property name="CanQuit" type="b" access="read"/>
    <property name="CanRaise" type="b" access="read"/>
    <property name="HasTrackList" type="b" access="read"/>
    
    <property name="DesktopEntry" type="s" access="read"/>
    <property name="SupportedUriSchemes" type="as" access="read"/>
    <property name="SupportedMimeTypes" type="as" access="read"/>
  </interface>
  <interface name="org.mpris.MediaPlayer2.Player">
    <method name="Next"/>
    <method name="Previous"/>
    <method name="Pause"/>
    <method name="PlayPause"/>
    <method name="Stop"/>
    <method name="Play"/>
    <property name="PlaybackStatus" type="s" access="read"/>
    <property name="Rate" type="d" access="read"/>
    <property name="Metadata" type="a{sv}" access="read"/>
    <property name="CanGoNext" type="b" access="read"/>
    <property name="CanGoPrevious" type="b" access="read"/>
    <property name="CanPlay" type="b" access="read"/>
    <property name="CanPause" type="b" access="read"/>
    <property name="CanControl" type="b" access="read"/>
  </interface>
</node>
"""

class MPRISService:
    def __init__(self, callbacks):
        self.cb = callbacks
        self.conn = None
        self.reg_ids = []
        self.owner_id = Gio.bus_own_name(
            Gio.BusType.SESSION,
            "org.mpris.MediaPlayer2.voxlite",
            Gio.BusNameOwnerFlags.NONE,
            self._on_bus_acquired,
            None,
            None
        )

    def _on_bus_acquired(self, conn, _name):
        self.conn = conn
        info = Gio.DBusNodeInfo.new_for_xml(MPRIS_XML)
        for iface in info.interfaces:
            rid = conn.register_object(
                "/org/mpris/MediaPlayer2",
                iface,
                self._on_method_call,
                self._on_get_property,
                None
            )
            self.reg_ids.append(rid)

    def _on_method_call(self, _conn, _sender, _path, iface, method, _params, invocation):
        if iface == "org.mpris.MediaPlayer2":
            if method == "Raise": GLib.idle_add(self.cb["raise"])
            elif method == "Quit": GLib.idle_add(self.cb["quit"])
        elif iface == "org.mpris.MediaPlayer2.Player":
            if method == "PlayPause": GLib.idle_add(self.cb["play_pause"])
            elif method == "Play": GLib.idle_add(self.cb["play"])
            elif method == "Pause": GLib.idle_add(self.cb["pause"])
            elif method == "Stop": GLib.idle_add(self.cb["stop"])
            elif method == "Next": GLib.idle_add(self.cb["next"])
            elif method == "Previous": GLib.idle_add(self.cb["prev"])
        invocation.return_value(None)

    def _build_metadata(self):
        title, artist = self.cb["get_meta"]()
        return {
            "mpris:trackid": GLib.Variant("o", "/org/mpris/MediaPlayer2/Track/1"),
            "xesam:title": GLib.Variant("s", title or "VoxLite"),
            "xesam:artist": GLib.Variant("as", [artist or "Neural TTS Reader"]),
        }

    def _on_get_property(self, _conn, _sender, _path, iface, prop):
        if iface == "org.mpris.MediaPlayer2":
            if prop == "Identity": return GLib.Variant("s", "VoxLite")
            if prop == "DesktopEntry": return GLib.Variant("s", "leitor-tts")
            if prop in ("CanQuit", "CanRaise"): return GLib.Variant("b", True)
            if prop == "HasTrackList": return GLib.Variant("b", False)
            if prop in ("SupportedUriSchemes", "SupportedMimeTypes"): return GLib.Variant("as", [])
        elif iface == "org.mpris.MediaPlayer2.Player":
            if prop == "PlaybackStatus": return GLib.Variant("s", self.cb["get_status"]())
            if prop == "Rate": return GLib.Variant("d", self.cb["get_rate"]())
            if prop == "Metadata": return GLib.Variant("a{sv}", self._build_metadata())
            if prop in ("CanGoNext", "CanGoPrevious", "CanPlay", "CanPause", "CanControl"):
                return GLib.Variant("b", True)
        return None

    def notify_state_changed(self):
        if not self.conn:
            return
        changed = {
            "PlaybackStatus": GLib.Variant("s", self.cb["get_status"]()),
            "Metadata": GLib.Variant("a{sv}", self._build_metadata()),
        }
        self.conn.emit_signal(
            None,
            "/org/mpris/MediaPlayer2",
            "org.freedesktop.DBus.Properties",
            "PropertiesChanged",
            GLib.Variant("(sa{sv}as)", ("org.mpris.MediaPlayer2.Player", changed, []))
        )

    def close(self):
        for rid in self.reg_ids:
            if self.conn:
                self.conn.unregister_object(rid)
        if self.owner_id:
            Gio.bus_unown_name(self.owner_id)
