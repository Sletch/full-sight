"""Full Sight - knowledge base.

Plain-English explanations for the processes and ports you are likely to meet on
a Windows 10/11 desktop. Anything not listed here is identified at runtime from
its file's publisher info and its install location.

Safety levels
  crit : ending it crashes Windows or logs you off - Full Sight refuses to.
  sys  : Windows component - ending it may break something; usually restarts.
  ok   : safe to end (save your work first).
  hog  : known resource hog - safe to end or postpone.
"""
import os
import re

# Category ids -> label + colour (validated categorical palette, dark surface).
CATEGORIES = {
    "web":   {"label": "Browsers & web",       "color": "#3987e5"},
    "upd":   {"label": "Updates & telemetry",  "color": "#d95926"},
    "sec":   {"label": "Security & VPN",       "color": "#199e70"},
    "core":  {"label": "Core Windows",         "color": "#c98500"},
    "app":   {"label": "Apps & games",         "color": "#d55181"},
    "svc":   {"label": "Services & drivers",   "color": "#0ca30c"},
    "dev":   {"label": "Dev & terminals",      "color": "#9085e9"},
    "other": {"label": "Unknown / other",      "color": "#898781"},
}

SAFETY = {
    "crit": "CRITICAL - ending it crashes Windows. Full Sight won't let you.",
    "sys": "Windows component - ending it can break features. It usually restarts itself.",
    "ok": "Safe to end (save your work first).",
    "hog": "Known resource hog - safe to end or postpone.",
    "unknown": "Unknown - inspect it before ending it.",
}

# name (lower-case) -> (category, friendly name, what it is, safety)
P = {
    # ------------------------------------------------------------ core windows
    "system idle process": ("core", "Idle (free CPU)", "Not a real program - it's the share of CPU doing nothing. A big number here is GOOD.", "crit"),
    "system": ("core", "Windows Kernel", "The heart of Windows: kernel, drivers and disk/network I/O. Sustained high CPU here usually means a misbehaving driver.", "crit"),
    "secure system": ("core", "Secure Kernel (VBS)", "Virtualization-based security's isolated mini-kernel that guards credentials.", "crit"),
    "registry": ("core", "Registry", "Keeps the Windows registry in memory. Totally normal.", "crit"),
    "memory compression": ("core", "Memory Compression", "Squeezes idle RAM pages so more fits. Big RAM here is normal - it's helping, not hogging.", "crit"),
    "smss.exe": ("core", "Session Manager", "The first user-mode process Windows starts; it builds the sign-in sessions.", "crit"),
    "csrss.exe": ("core", "Client/Server Runtime", "Core Windows subsystem (consoles, shutdown). Ending it = instant blue screen.", "crit"),
    "wininit.exe": ("core", "Windows Start-Up", "Launches services and the security authority at boot. Ending it = blue screen.", "crit"),
    "winlogon.exe": ("core", "Windows Logon", "Handles sign-in, sign-out, Ctrl+Alt+Del and the lock screen.", "crit"),
    "services.exe": ("core", "Service Control Manager", "Starts, stops and babysits every Windows service.", "crit"),
    "lsass.exe": ("core", "Local Security Authority", "Checks passwords and holds login tokens. Attackers love dumping it - it must live in System32.", "crit"),
    "lsaiso.exe": ("core", "Credential Guard", "Isolated vault for credentials (Credential Guard).", "crit"),
    "logonui.exe": ("core", "Logon Screen", "The sign-in screen.", "crit"),
    "userinit.exe": ("core", "Userinit", "Starts your desktop at sign-in, then should exit. If it keeps running, investigate.", "sys"),
    "dwm.exe": ("core", "Desktop Window Manager", "Draws every window, shadow and animation. High CPU = heavy graphics or a GPU driver problem.", "crit"),
    "fontdrvhost.exe": ("core", "Font Driver Host", "Renders fonts in a sandbox so a booby-trapped font can't hurt the kernel.", "sys"),
    "svchost.exe": ("svc", "Service Host", "A container that runs Windows services. Look at 'hosts' to see which services live inside.", "sys"),

    # ------------------------------------------------------------ shell & services
    "explorer.exe": ("svc", "Windows Explorer (shell)", "Your taskbar, desktop, Start button and File Explorer. Safe to restart if the taskbar freezes.", "ok"),
    "sihost.exe": ("svc", "Shell Infrastructure Host", "Powers Action Center, notifications and parts of the shell.", "sys"),
    "taskhostw.exe": ("svc", "Task Host", "Runs scheduled tasks and background DLL jobs.", "sys"),
    "ctfmon.exe": ("svc", "Text Input (CTF Loader)", "Keyboard layouts, language bar, handwriting and the touch keyboard.", "sys"),
    "conhost.exe": ("svc", "Console Window Host", "The engine behind every command prompt / terminal window.", "sys"),
    "openconsole.exe": ("dev", "Terminal Console Host", "Windows Terminal's console engine.", "ok"),
    "runtimebroker.exe": ("svc", "Runtime Broker", "Checks permissions (camera, location, files) for Store apps. Several copies is normal.", "sys"),
    "dllhost.exe": ("svc", "COM Surrogate", "Runs COM components such as thumbnail makers. Should live in System32.", "sys"),
    "spoolsv.exe": ("svc", "Print Spooler", "Queues print jobs. No printer? It can be disabled - it has a history of security bugs.", "sys"),
    "searchindexer.exe": ("svc", "Windows Search Indexer", "Indexes your files so search is fast. Can hammer CPU/disk on old PCs after big file changes.", "hog"),
    "searchprotocolhost.exe": ("svc", "Search Protocol Host", "Helper for the search indexer.", "hog"),
    "searchfilterhost.exe": ("svc", "Search Filter Host", "Reads file contents for the search indexer.", "hog"),
    "searchapp.exe": ("svc", "Windows Search UI", "The search box in the taskbar / Start menu.", "ok"),
    "searchui.exe": ("svc", "Cortana / Search UI", "Older Windows search & Cortana interface.", "ok"),
    "searchhost.exe": ("svc", "Windows Search Host", "Search UI.", "ok"),
    "startmenuexperiencehost.exe": ("svc", "Start Menu", "Draws the Start menu.", "ok"),
    "shellexperiencehost.exe": ("svc", "Shell Experience Host", "Start tiles, clock flyout and notification UI.", "ok"),
    "textinputhost.exe": ("svc", "Text Input Host", "Touch keyboard, emoji panel and voice typing.", "ok"),
    "lockapp.exe": ("svc", "Lock Screen", "Shows the lock screen.", "ok"),
    "applicationframehost.exe": ("svc", "App Frame Host", "Draws the window frames of Store apps.", "ok"),
    "systemsettings.exe": ("svc", "Settings", "The Windows Settings app.", "ok"),
    "systemsettingsbroker.exe": ("svc", "Settings Broker", "Helper for the Settings app.", "ok"),
    "wmiprvse.exe": ("svc", "WMI Provider Host", "Answers system-info queries (WMI). High CPU = some app is asking far too often.", "sys"),
    "wmiadap.exe": ("svc", "WMI Performance Adapter", "Refreshes performance counters for WMI.", "ok"),
    "wmiapsrv.exe": ("svc", "WMI Performance Adapter", "Refreshes performance counters for WMI.", "ok"),
    "unsecapp.exe": ("svc", "WMI Sink", "Receives WMI callbacks for apps.", "sys"),
    "audiodg.exe": ("svc", "Audio Engine", "Windows audio mixing & sound effects. High CPU = audio enhancements or a bad audio driver.", "sys"),
    "backgroundtaskhost.exe": ("svc", "Background Task Host", "Runs background jobs for Store apps.", "ok"),
    "sppsvc.exe": ("svc", "Software Protection", "Windows activation / licensing.", "sys"),
    "sppextcomobj.exe": ("svc", "Activation Broker", "Windows activation helper.", "sys"),
    "wudfhost.exe": ("svc", "Driver Framework Host", "Runs user-mode drivers (USB, sensors, fingerprint readers).", "sys"),
    "dashost.exe": ("svc", "Device Association", "Pairs Bluetooth & network devices.", "sys"),
    "wlanext.exe": ("svc", "Wi-Fi Extensibility", "Wi-Fi driver helper.", "sys"),
    "presentationfontcache.exe": ("svc", "WPF Font Cache", "Font cache for .NET WPF apps.", "ok"),
    "msdtc.exe": ("svc", "Transaction Coordinator", "Coordinates database transactions. Rarely needed at home.", "sys"),
    "vds.exe": ("svc", "Virtual Disk Service", "Disk management helper.", "sys"),
    "sdiagnhost.exe": ("svc", "Troubleshooter", "A Windows troubleshooter is running.", "ok"),
    "werfault.exe": ("svc", "Error Reporting", "An app just crashed and Windows is collecting the report.", "ok"),
    "wermgr.exe": ("upd", "Error Report Uploader", "Sends crash reports to Microsoft.", "ok"),
    "rundll32.exe": ("svc", "Run DLL", "Runs code from a DLL. Normal for Windows, but also a favourite malware trick - check its command line.", "sys"),
    "regsvr32.exe": ("svc", "Register Server", "Registers DLLs; should be short-lived. Internet connections from it = investigate.", "ok"),
    "mshta.exe": ("svc", "HTML Application Host", "Runs .hta scripts. Rare today - and a classic malware launcher.", "ok"),
    "wscript.exe": ("svc", "Windows Script Host", "Runs VBScript/JScript files. Investigate if you didn't start a script.", "ok"),
    "cscript.exe": ("svc", "Console Script Host", "Runs VBScript/JScript in a console. Investigate if unexpected.", "ok"),
    "certutil.exe": ("svc", "Certificate Utility", "Certificate tool - also abused by malware to download files.", "ok"),
    "bitsadmin.exe": ("svc", "BITS Admin", "Background transfer tool - also abused to download malware.", "ok"),
    "msiexec.exe": ("upd", "Windows Installer", "Installing, repairing or removing software.", "ok"),
    "consent.exe": ("sec", "UAC Prompt", "The 'Do you want to allow this app to make changes?' prompt.", "sys"),
    "smartscreen.exe": ("sec", "SmartScreen", "Checks downloads and apps against Microsoft's reputation service.", "sys"),
    "taskmgr.exe": ("dev", "Task Manager", "Windows Task Manager - Full Sight's little cousin.", "ok"),
    "perfmon.exe": ("dev", "Performance Monitor", "Windows performance monitor.", "ok"),
    "resmon.exe": ("dev", "Resource Monitor", "Windows resource monitor.", "ok"),
    "mmc.exe": ("dev", "Management Console", "Admin tools like Device Manager, Services and Event Viewer.", "ok"),
    "regedit.exe": ("dev", "Registry Editor", "The registry editor.", "ok"),
    "notepad.exe": ("app", "Notepad", "Plain text editor.", "ok"),
    "mspaint.exe": ("app", "Paint", "Paint.", "ok"),
    "calculatorapp.exe": ("app", "Calculator", "Calculator.", "ok"),
    "calculator.exe": ("app", "Calculator", "Calculator.", "ok"),
    "snippingtool.exe": ("app", "Snipping Tool", "Screenshot tool.", "ok"),
    "screenclippinghost.exe": ("app", "Screen Snip", "Screenshot tool.", "ok"),
    "settingsynchost.exe": ("svc", "Settings Sync", "Syncs your Windows settings across devices.", "ok"),
    "crossdeviceresume.exe": ("svc", "Cross-Device Resume", "Continue-on-PC features with your phone.", "ok"),
    "smss": ("core", "Session Manager", "First user-mode process.", "crit"),
    "winstore.app.exe": ("app", "Microsoft Store", "The Microsoft Store app.", "ok"),
    "microsoft.photos.exe": ("app", "Photos", "Photos app. Can chew CPU while it indexes your pictures.", "hog"),
    "video.ui.exe": ("app", "Movies & TV", "Video player.", "ok"),
    "hxoutlook.exe": ("app", "Mail & Calendar", "Built-in Mail app.", "ok"),
    "hxtsr.exe": ("app", "Mail & Calendar sync", "Background sync for the Mail app.", "ok"),
    "hxaccounts.exe": ("app", "Mail accounts", "Mail app accounts helper.", "ok"),
    "yourphone.exe": ("app", "Phone Link", "Links your phone to the PC.", "ok"),
    "phoneexperiencehost.exe": ("app", "Phone Link", "Links your phone to the PC.", "ok"),
    "widgets.exe": ("app", "Widgets", "News & weather widgets (uses WebView2 underneath).", "ok"),
    "widgetservice.exe": ("app", "Widgets service", "Widgets backend.", "ok"),
    "gamebar.exe": ("app", "Xbox Game Bar", "Win+G overlay for capture & stats.", "ok"),
    "gamebarftserver.exe": ("app", "Xbox Game Bar", "Game Bar helper.", "ok"),
    "gamingservices.exe": ("app", "Xbox Gaming Services", "Xbox app / Game Pass backend.", "sys"),
    "gamingservicesnet.exe": ("app", "Xbox Gaming Services", "Xbox networking backend.", "sys"),
    "xboxpcapp.exe": ("app", "Xbox app", "Xbox app.", "ok"),
    "skypeapp.exe": ("app", "Skype", "Skype.", "ok"),
    "skypebackgroundhost.exe": ("app", "Skype background", "Skype background helper.", "ok"),

    # ------------------------------------------------------------ security & vpn
    "msmpeng.exe": ("sec", "Microsoft Defender Antivirus", "Real-time malware scanning. A classic CPU hog on older PCs during scans or big file copies. Don't kill it - schedule scans for idle time instead.", "sys"),
    "nissrv.exe": ("sec", "Defender Network Inspection", "Watches network traffic for known exploits.", "sys"),
    "mpcmdrun.exe": ("sec", "Defender command line", "Running a scheduled scan or a signature update.", "ok"),
    "mpdefendercoreservice.exe": ("sec", "Defender Core Service", "Microsoft Defender core service.", "sys"),
    "securityhealthservice.exe": ("sec", "Windows Security", "Monitors your security status.", "sys"),
    "securityhealthsystray.exe": ("sec", "Windows Security tray", "The shield icon in the system tray.", "ok"),
    "securityhealthhost.exe": ("sec", "Windows Security host", "Windows Security helper.", "ok"),
    "sgrmbroker.exe": ("sec", "System Guard", "Checks Windows' integrity while it runs.", "sys"),
    "mbam.exe": ("sec", "Malwarebytes", "Malwarebytes anti-malware.", "ok"),
    "mbamservice.exe": ("sec", "Malwarebytes service", "Malwarebytes real-time protection.", "sys"),
    "mbamtray.exe": ("sec", "Malwarebytes tray", "Malwarebytes tray icon.", "ok"),
    "avp.exe": ("sec", "Kaspersky", "Kaspersky antivirus.", "sys"),
    "avpui.exe": ("sec", "Kaspersky UI", "Kaspersky interface.", "ok"),
    "avastsvc.exe": ("sec", "Avast", "Avast antivirus service.", "sys"),
    "avastui.exe": ("sec", "Avast UI", "Avast interface.", "ok"),
    "avgsvc.exe": ("sec", "AVG", "AVG antivirus service.", "sys"),
    "avgui.exe": ("sec", "AVG UI", "AVG interface.", "ok"),
    "ekrn.exe": ("sec", "ESET", "ESET antivirus kernel.", "sys"),
    "egui.exe": ("sec", "ESET UI", "ESET interface.", "ok"),
    "bdagent.exe": ("sec", "Bitdefender", "Bitdefender agent.", "ok"),
    "vsserv.exe": ("sec", "Bitdefender service", "Bitdefender scanning service.", "sys"),
    "mcshield.exe": ("sec", "McAfee", "McAfee scanner. Notoriously heavy on old PCs.", "sys"),
    "bdservicehost.exe": ("sec", "Bitdefender Security Service", "Bitdefender's main protection engine (several copies is normal).", "sys"),
    "bdntwrk.exe": ("sec", "Bitdefender Network Protection", "Bitdefender's web & network traffic filter.", "sys"),
    "bdredline.exe": ("sec", "Bitdefender RedLine", "Bitdefender update & remediation agent.", "sys"),
    "bdvpnservice.exe": ("sec", "Bitdefender VPN service", "Bitdefender's VPN backend.", "ok"),
    "bdvpnapp.exe": ("sec", "Bitdefender VPN", "Bitdefender VPN app.", "ok"),
    "bdwtxag.exe": ("sec", "Bitdefender agent", "Bitdefender helper.", "ok"),
    "updatesrv.exe": ("sec", "Bitdefender Update Service", "Downloads Bitdefender updates.", "sys"),
    "productagentservice.exe": ("sec", "Bitdefender Product Agent", "Bitdefender management agent.", "sys"),
    "wsccommunicator.exe": ("sec", "Bitdefender Security Center link", "Tells Windows Security that Bitdefender is protecting you.", "sys"),
    "wmiregistrationservice.exe": ("sec", "Bitdefender WMI Registration", "Registers Bitdefender with Windows (WMI).", "sys"),
    "nordupdateservice.exe": ("upd", "NordVPN updater", "Keeps NordVPN up to date.", "ok"),
    "nordsec-threatprotection-service.exe": ("sec", "NordVPN Threat Protection", "NordVPN's ad/malware blocking service.", "ok"),
    "nordvpn-service.exe": ("sec", "NordVPN service", "NordVPN background service.", "ok"),
    "ossec-agent.exe": ("sec", "OSSEC HIDS agent", "Host intrusion detection agent - often installed by IT departments. On a second-hand PC, it may be a leftover.", "ok"),
    "sqlwriter.exe": ("svc", "SQL Server VSS Writer", "Lets backups snapshot SQL Server databases. Installed with SQL Server / some apps.", "ok"),
    "cowork-svc.exe": ("dev", "Claude background service", "Background service of the Claude desktop app.", "ok"),
    "flvga_tray.exe": ("svc", "Fresco Logic USB display tray", "Tray app for a USB display adapter (Fresco Logic).", "ok"),
    "medal.exe": ("app", "Medal", "Game clip recorder - records gameplay in the background (costs CPU/GPU).", "ok"),
    "nortonsecurity.exe": ("sec", "Norton", "Norton security.", "sys"),
    "tailscaled.exe": ("sec", "Tailscale (engine)", "Tailscale VPN engine - joins this PC to a private mesh network (a tailnet).", "ok"),
    "tailscale-ipn.exe": ("sec", "Tailscale (tray)", "Tailscale tray app.", "ok"),
    "tailscale.exe": ("sec", "Tailscale CLI", "Tailscale command line.", "ok"),
    "openvpn.exe": ("sec", "OpenVPN", "OpenVPN tunnel.", "ok"),
    "openvpn-gui.exe": ("sec", "OpenVPN GUI", "OpenVPN interface.", "ok"),
    "openvpnserv.exe": ("sec", "OpenVPN service", "OpenVPN background service.", "ok"),
    "wireguard.exe": ("sec", "WireGuard", "WireGuard VPN.", "ok"),
    "nordvpn.exe": ("sec", "NordVPN", "NordVPN app.", "ok"),
    "protonvpn.exe": ("sec", "Proton VPN", "Proton VPN app.", "ok"),
    "protonvpnservice.exe": ("sec", "Proton VPN service", "Proton VPN background service.", "ok"),
    "expressvpn.exe": ("sec", "ExpressVPN", "ExpressVPN app.", "ok"),
    "zerotier-one_x64.exe": ("sec", "ZeroTier", "ZeroTier virtual network.", "ok"),
    "zerotier_desktop_ui.exe": ("sec", "ZeroTier UI", "ZeroTier tray app.", "ok"),
    "mullvad-daemon.exe": ("sec", "Mullvad VPN service", "Mullvad VPN background service.", "ok"),
    "mullvad vpn.exe": ("sec", "Mullvad VPN", "Mullvad VPN app.", "ok"),
    "warp-svc.exe": ("sec", "Cloudflare WARP service", "Cloudflare WARP (1.1.1.1) VPN service.", "ok"),
    "cloudflare warp.exe": ("sec", "Cloudflare WARP", "Cloudflare WARP app.", "ok"),
    "netbird.exe": ("sec", "NetBird", "NetBird mesh VPN.", "ok"),
    "netbird-ui.exe": ("sec", "NetBird UI", "NetBird tray app.", "ok"),
    "twingate.exe": ("sec", "Twingate", "Twingate zero-trust VPN app.", "ok"),
    "twingate.service.exe": ("sec", "Twingate service", "Twingate background service.", "ok"),
    "surfshark.exe": ("sec", "Surfshark", "Surfshark VPN app.", "ok"),
    "windscribe.exe": ("sec", "Windscribe", "Windscribe VPN app.", "ok"),
    "windscribeservice.exe": ("sec", "Windscribe service", "Windscribe background service.", "ok"),
    "pia-client.exe": ("sec", "Private Internet Access", "PIA VPN app.", "ok"),
    "pia-service.exe": ("sec", "PIA service", "Private Internet Access background service.", "ok"),
    "pangps.exe": ("sec", "GlobalProtect service", "Palo Alto GlobalProtect VPN service (usually a work VPN).", "ok"),
    "pangpa.exe": ("sec", "GlobalProtect", "Palo Alto GlobalProtect VPN app.", "ok"),
    "vpnagent.exe": ("sec", "Cisco Secure Client service", "Cisco AnyConnect / Secure Client VPN service (usually a work VPN).", "ok"),
    "vpnui.exe": ("sec", "Cisco Secure Client", "Cisco AnyConnect / Secure Client VPN app.", "ok"),
    "nortonsvc.exe": ("sec", "Norton service", "Norton 360 protection service.", "sys"),
    "mfemms.exe": ("sec", "McAfee service host", "McAfee management service.", "sys"),
    "mfevtps.exe": ("sec", "McAfee validation", "McAfee process validation service.", "sys"),
    "mcapexe.exe": ("sec", "McAfee access protection", "McAfee access protection.", "sys"),
    "modulecoreservice.exe": ("sec", "McAfee module core", "McAfee core service.", "sys"),
    "afwserv.exe": ("sec", "Avast/AVG firewall", "Avast / AVG firewall service.", "sys"),
    "aswidsagent.exe": ("sec", "Avast/AVG behaviour shield", "Avast / AVG behaviour monitoring.", "sys"),
    "aswengsrv.exe": ("sec", "Avast/AVG engine", "Avast / AVG scanning engine.", "sys"),
    "eguiproxy.exe": ("sec", "ESET UI helper", "ESET interface helper.", "ok"),
    "sophosui.exe": ("sec", "Sophos UI", "Sophos interface.", "ok"),
    "sedservice.exe": ("sec", "Sophos Endpoint Defense", "Sophos protection service.", "sys"),
    "coreserviceshell.exe": ("sec", "Trend Micro", "Trend Micro protection service.", "sys"),
    "uiseagnt.exe": ("sec", "Trend Micro UI", "Trend Micro interface agent.", "ok"),
    "wrsa.exe": ("sec", "Webroot", "Webroot SecureAnywhere.", "sys"),
    "avguard.exe": ("sec", "Avira real-time protection", "Avira real-time scanner.", "sys"),
    "avira.servicehost.exe": ("sec", "Avira service", "Avira background service.", "sys"),
    "fshoster32.exe": ("sec", "F-Secure", "F-Secure protection host.", "sys"),
    "tor.exe": ("sec", "Tor", "Tor anonymity network relay/client.", "ok"),

    # ------------------------------------------------------------ updates & telemetry
    "compattelrunner.exe": ("upd", "Compatibility Telemetry", "Scans your PC and phones usage data home to Microsoft. Notorious CPU/disk hog on older PCs - safe to end.", "hog"),
    "devicecensus.exe": ("upd", "Device Census", "Telemetry: reports device info to Microsoft.", "hog"),
    "aggregatorhost.exe": ("upd", "Telemetry Aggregator", "Collects diagnostic data.", "hog"),
    "mousocoreworker.exe": ("upd", "Windows Update Orchestrator", "Checks for and manages Windows updates.", "hog"),
    "usoclient.exe": ("upd", "Update Session Orchestrator", "Triggers Windows Update scans.", "ok"),
    "wuauclt.exe": ("upd", "Windows Update client", "Windows Update agent.", "ok"),
    "tiworker.exe": ("upd", "Modules Installer Worker", "Installs Windows updates. Heavy CPU/disk - best to let it finish.", "hog"),
    "trustedinstaller.exe": ("upd", "Windows Modules Installer", "Installs/removes updates and Windows features.", "sys"),
    "sihclient.exe": ("upd", "Update Healing Client", "Repairs Windows Update components.", "ok"),
    "waasmedicagent.exe": ("upd", "Update Medic", "Repairs Windows Update when it breaks. Can spike CPU.", "hog"),
    "musnotification.exe": ("upd", "Update notifications", "Windows Update reminders.", "ok"),
    "musnotifyicon.exe": ("upd", "Update notifications", "Windows Update reminders.", "ok"),
    "musnotificationux.exe": ("upd", "Update notifications", "Windows Update reminders.", "ok"),
    "upfc.exe": ("upd", "Update Facilitator", "Prepares the system for updates.", "ok"),
    "mscorsvw.exe": ("upd", ".NET Optimizer", "Pre-compiles .NET code after updates. Heavy for a while, then done - let it finish.", "hog"),
    "ngen.exe": ("upd", ".NET Optimizer", "Pre-compiles .NET code after updates.", "hog"),
    "ngentask.exe": ("upd", ".NET Optimizer task", "Pre-compiles .NET code after updates.", "hog"),
    "dmclient.exe": ("upd", "Device Management", "Feedback & device management client.", "ok"),
    "microsoftedgeupdate.exe": ("upd", "Edge Updater", "Keeps Microsoft Edge up to date.", "ok"),
    "googleupdate.exe": ("upd", "Google Updater", "Keeps Chrome & Google apps updated.", "ok"),
    "googlecrashhandler.exe": ("upd", "Google Crash Handler", "Sends Google app crash reports.", "ok"),
    "googlecrashhandler64.exe": ("upd", "Google Crash Handler", "Sends Google app crash reports.", "ok"),
    "software_reporter_tool.exe": ("upd", "Chrome Cleanup Scanner", "Chrome's junkware scanner. Can eat CPU for minutes - safe to end.", "hog"),
    "officeclicktorun.exe": ("upd", "Office Click-to-Run", "Keeps Microsoft Office updated and streams Office features.", "sys"),
    "officec2rclient.exe": ("upd", "Office updater", "Microsoft Office update client.", "ok"),
    "onedrivestandaloneupdater.exe": ("upd", "OneDrive updater", "Updates OneDrive.", "ok"),
    "jusched.exe": ("upd", "Java Update Scheduler", "Checks for Java updates.", "hog"),
    "jucheck.exe": ("upd", "Java Update Checker", "Checks for Java updates.", "ok"),
    "adobearm.exe": ("upd", "Adobe Updater", "Adobe Acrobat/Reader updater.", "ok"),
    "armsvc.exe": ("upd", "Adobe Update Service", "Adobe Acrobat update service.", "ok"),
    "esrv.exe": ("upd", "Intel Telemetry (SUR)", "Intel System Usage Report telemetry. Safe to remove via Intel Driver Assistant.", "hog"),
    "esrv_svc.exe": ("upd", "Intel Telemetry (SUR)", "Intel System Usage Report telemetry.", "hog"),
    "nvtelemetrycontainer.exe": ("upd", "NVIDIA Telemetry", "NVIDIA usage telemetry.", "hog"),

    # ------------------------------------------------------------ drivers & hardware
    "igfxem.exe": ("svc", "Intel Graphics helper", "Intel graphics event monitor.", "ok"),
    "igfxhk.exe": ("svc", "Intel Graphics hotkeys", "Intel graphics hotkey helper.", "ok"),
    "igfxtray.exe": ("svc", "Intel Graphics tray", "Intel graphics tray icon.", "ok"),
    "igfxcuiservice.exe": ("svc", "Intel Graphics service", "Intel graphics control service.", "sys"),
    "igfxext.exe": ("svc", "Intel Graphics extension", "Intel graphics helper.", "ok"),
    "igcctray.exe": ("svc", "Intel Graphics Command Center", "Intel graphics tray.", "ok"),
    "igcc.exe": ("svc", "Intel Graphics Command Center", "Intel graphics settings.", "ok"),
    "intelcphdcpsvc.exe": ("svc", "Intel HDCP service", "Intel content-protection service for protected video.", "sys"),
    "intelcphecisvc.exe": ("svc", "Intel HECI service", "Intel Management Engine interface.", "sys"),
    "jhi_service.exe": ("svc", "Intel DAL host", "Intel Dynamic Application Loader (Management Engine).", "sys"),
    "lms.exe": ("svc", "Intel Management (LMS)", "Intel ME local manageability. Can expose AMT remote-management ports; disable if you don't use vPro.", "sys"),
    "dsaservice.exe": ("svc", "Intel Driver Assistant", "Checks for Intel driver updates.", "ok"),
    "dsatray.exe": ("svc", "Intel Driver Assistant tray", "Intel driver update tray.", "ok"),
    "rtkaudioservice64.exe": ("svc", "Realtek Audio service", "Realtek sound driver service.", "sys"),
    "rtkauduservice64.exe": ("svc", "Realtek Audio service", "Realtek sound driver service.", "sys"),
    "ravbg64.exe": ("svc", "Realtek Audio background", "Realtek audio helper.", "ok"),
    "rtkngui64.exe": ("svc", "Realtek Audio Manager", "Realtek audio control panel.", "ok"),
    "rthdvcpl.exe": ("svc", "Realtek HD Audio Manager", "Realtek audio control panel.", "ok"),
    "nvcontainer.exe": ("svc", "NVIDIA Container", "Hosts NVIDIA services (GeForce Experience, telemetry, overlay).", "ok"),
    "nvdisplay.container.exe": ("svc", "NVIDIA Display Container", "NVIDIA control panel & display services.", "sys"),
    "nvidia share.exe": ("svc", "NVIDIA Overlay", "GeForce Experience overlay / ShadowPlay.", "ok"),
    "nvidia web helper.exe": ("svc", "NVIDIA Web Helper", "GeForce Experience web helper.", "ok"),
    "nvsphelper64.exe": ("svc", "NVIDIA ShadowPlay helper", "Instant replay / recording helper.", "ok"),
    "atiesrxx.exe": ("svc", "AMD External Events", "AMD graphics driver service.", "sys"),
    "atieclxx.exe": ("svc", "AMD External Events client", "AMD graphics driver helper.", "sys"),
    "radeonsoftware.exe": ("svc", "AMD Radeon Software", "AMD graphics control panel.", "ok"),
    "amdrsserv.exe": ("svc", "AMD Radeon service", "AMD software service.", "ok"),
    "lghub.exe": ("svc", "Logitech G HUB", "Logitech gaming gear software.", "ok"),
    "lghub_agent.exe": ("svc", "Logitech G HUB agent", "Logitech G HUB background agent.", "ok"),
    "lghub_updater.exe": ("upd", "Logitech G HUB updater", "Logitech updater.", "ok"),
    "lghub_system_tray.exe": ("svc", "Logitech G HUB tray", "Logitech tray.", "ok"),
    "icue.exe": ("svc", "Corsair iCUE", "Corsair RGB & device software. Known to be heavy.", "hog"),
    "steelseriesgg.exe": ("svc", "SteelSeries GG", "SteelSeries device software.", "ok"),
    "steelseriesengine.exe": ("svc", "SteelSeries Engine", "SteelSeries device software.", "ok"),
    "ipoint.exe": ("svc", "Microsoft Mouse software", "Mouse & Keyboard Center.", "ok"),
    "itype.exe": ("svc", "Microsoft Keyboard software", "Mouse & Keyboard Center.", "ok"),
    "mdnsresponder.exe": ("svc", "Bonjour (Apple)", "Apple's network discovery, installed with iTunes or printer software. Listens on UDP 5353.", "ok"),
    "applemobiledeviceservice.exe": ("svc", "Apple Mobile Device", "Talks to iPhones/iPads over USB.", "ok"),
    "ituneshelper.exe": ("app", "iTunes Helper", "Starts iTunes when an iPhone connects.", "ok"),

    # ------------------------------------------------------------ browsers & web views
    "chrome.exe": ("web", "Google Chrome", "Chrome runs one process per tab, extension and helper - dozens of copies is normal (and hungry).", "ok"),
    "msedge.exe": ("web", "Microsoft Edge", "Edge runs one process per tab/extension. Often pre-launched at startup even if you never open it.", "ok"),
    "msedgewebview2.exe": ("web", "Edge WebView2", "A hidden browser engine that apps (Widgets, Teams, Office, Claude...) use to draw their UI.", "ok"),
    "firefox.exe": ("web", "Mozilla Firefox", "Firefox (several processes for tabs & sandboxing).", "ok"),
    "brave.exe": ("web", "Brave", "Brave browser.", "ok"),
    "opera.exe": ("web", "Opera", "Opera / Opera GX browser.", "ok"),
    "vivaldi.exe": ("web", "Vivaldi", "Vivaldi browser.", "ok"),
    "waterfox.exe": ("web", "Waterfox", "Waterfox browser.", "ok"),
    "librewolf.exe": ("web", "LibreWolf", "LibreWolf browser.", "ok"),
    "iexplore.exe": ("web", "Internet Explorer", "Retired browser - shouldn't really be running anymore.", "ok"),
    "arc.exe": ("web", "Arc", "Arc browser.", "ok"),

    # ------------------------------------------------------------ apps & games
    "discord.exe": ("app", "Discord", "Discord chat (Electron - several processes).", "ok"),
    "slack.exe": ("app", "Slack", "Slack chat.", "ok"),
    "telegram.exe": ("app", "Telegram", "Telegram messenger.", "ok"),
    "whatsapp.exe": ("app", "WhatsApp", "WhatsApp desktop.", "ok"),
    "signal.exe": ("app", "Signal", "Signal messenger.", "ok"),
    "zoom.exe": ("app", "Zoom", "Zoom meetings.", "ok"),
    "teams.exe": ("app", "Microsoft Teams (classic)", "Teams. Heavy on old PCs.", "ok"),
    "ms-teams.exe": ("app", "Microsoft Teams", "Teams.", "ok"),
    "msteams.exe": ("app", "Microsoft Teams", "Teams.", "ok"),
    "skype.exe": ("app", "Skype", "Skype.", "ok"),
    "outlook.exe": ("app", "Outlook", "Microsoft Outlook.", "ok"),
    "olk.exe": ("app", "Outlook (new)", "The new Outlook app.", "ok"),
    "winword.exe": ("app", "Word", "Microsoft Word.", "ok"),
    "excel.exe": ("app", "Excel", "Microsoft Excel.", "ok"),
    "powerpnt.exe": ("app", "PowerPoint", "Microsoft PowerPoint.", "ok"),
    "onenote.exe": ("app", "OneNote", "Microsoft OneNote.", "ok"),
    "onenotem.exe": ("app", "OneNote launcher", "OneNote quick launcher.", "ok"),
    "msaccess.exe": ("app", "Access", "Microsoft Access.", "ok"),
    "onedrive.exe": ("app", "OneDrive", "Syncs your files to Microsoft's cloud - uses CPU/disk while syncing.", "ok"),
    "filecoauth.exe": ("app", "OneDrive co-authoring", "Office co-authoring helper.", "ok"),
    "microsoft.sharepoint.exe": ("app", "OneDrive / SharePoint", "OneDrive sync helper.", "ok"),
    "dropbox.exe": ("app", "Dropbox", "Dropbox sync.", "ok"),
    "googledrivefs.exe": ("app", "Google Drive", "Google Drive sync.", "ok"),
    "spotify.exe": ("app", "Spotify", "Spotify music.", "ok"),
    "vlc.exe": ("app", "VLC", "VLC media player.", "ok"),
    "obs64.exe": ("app", "OBS Studio", "Screen recording / streaming. Heavy by design.", "ok"),
    "audacity.exe": ("app", "Audacity", "Audio editor.", "ok"),
    "acrobat.exe": ("app", "Adobe Acrobat", "PDF reader/editor.", "ok"),
    "acrord32.exe": ("app", "Adobe Reader", "PDF reader.", "ok"),
    "adobecollabsync.exe": ("app", "Adobe Collab Sync", "Acrobat cloud sync. Known to waste CPU - safe to end.", "hog"),
    "creative cloud.exe": ("app", "Adobe Creative Cloud", "Adobe app manager.", "ok"),
    "ccxprocess.exe": ("app", "Adobe CCX Process", "Creative Cloud helper. Often unnecessary - safe to end.", "hog"),
    "adobeipcbroker.exe": ("app", "Adobe IPC Broker", "Adobe helper.", "ok"),
    "coresync.exe": ("app", "Adobe Core Sync", "Creative Cloud file sync.", "ok"),
    "everything.exe": ("app", "Everything", "Instant file search (voidtools).", "ok"),
    "7zfm.exe": ("app", "7-Zip", "Archive manager.", "ok"),
    "7zg.exe": ("app", "7-Zip", "Archive manager.", "ok"),
    "winrar.exe": ("app", "WinRAR", "Archive manager.", "ok"),
    "qbittorrent.exe": ("app", "qBittorrent", "Torrent client - opens many connections and an inbound port.", "ok"),
    "utorrent.exe": ("app", "uTorrent", "Torrent client (old versions bundled adware/miners).", "ok"),
    "bittorrent.exe": ("app", "BitTorrent", "Torrent client.", "ok"),
    "steam.exe": ("app", "Steam", "Steam game launcher.", "ok"),
    "steamwebhelper.exe": ("app", "Steam web helper", "Steam's built-in browser (store, chat). Several copies is normal.", "ok"),
    "steamservice.exe": ("app", "Steam service", "Steam client service.", "ok"),
    "epicgameslauncher.exe": ("app", "Epic Games Launcher", "Epic game launcher.", "ok"),
    "epicwebhelper.exe": ("app", "Epic web helper", "Epic launcher's browser.", "ok"),
    "battle.net.exe": ("app", "Battle.net", "Blizzard launcher.", "ok"),
    "eadesktop.exe": ("app", "EA app", "EA game launcher.", "ok"),
    "eabackgroundservice.exe": ("app", "EA background service", "EA launcher service.", "ok"),
    "origin.exe": ("app", "Origin", "Old EA launcher.", "ok"),
    "galaxyclient.exe": ("app", "GOG Galaxy", "GOG game launcher.", "ok"),
    "upc.exe": ("app", "Ubisoft Connect", "Ubisoft launcher.", "ok"),
    "riotclientservices.exe": ("app", "Riot Client", "Riot Games launcher.", "ok"),
    "riotclientux.exe": ("app", "Riot Client", "Riot Games launcher.", "ok"),
    "leagueclient.exe": ("app", "League of Legends", "League client.", "ok"),
    "vgc.exe": ("app", "Riot Vanguard", "Riot's kernel-level anti-cheat. Runs all the time once installed.", "sys"),
    "vgtray.exe": ("app", "Riot Vanguard tray", "Vanguard tray icon.", "ok"),
    "easyanticheat.exe": ("app", "Easy Anti-Cheat", "Game anti-cheat service.", "ok"),
    "easyanticheat_eos.exe": ("app", "Easy Anti-Cheat", "Game anti-cheat service.", "ok"),
    "beservice.exe": ("app", "BattlEye", "Game anti-cheat service.", "ok"),
    "faceit.exe": ("app", "FACEIT", "FACEIT client.", "ok"),
    "faceitservice.exe": ("app", "FACEIT anti-cheat", "FACEIT kernel anti-cheat service.", "sys"),
    "robloxplayerbeta.exe": ("app", "Roblox", "Roblox.", "ok"),
    "minecraft.exe": ("app", "Minecraft Launcher", "Minecraft launcher.", "ok"),
    "wallpaper32.exe": ("app", "Wallpaper Engine", "Animated wallpapers - costs CPU/GPU all the time.", "hog"),
    "wallpaper64.exe": ("app", "Wallpaper Engine", "Animated wallpapers - costs CPU/GPU all the time.", "hog"),
    "rainmeter.exe": ("app", "Rainmeter", "Desktop widgets.", "ok"),
    "msiafterburner.exe": ("app", "MSI Afterburner", "GPU tuning & monitoring.", "ok"),
    "rtss.exe": ("app", "RivaTuner Statistics", "FPS overlay.", "ok"),
    "hwinfo64.exe": ("app", "HWiNFO", "Hardware monitor.", "ok"),
    "cpuz.exe": ("app", "CPU-Z", "CPU info tool.", "ok"),
    "chatgpt.exe": ("app", "ChatGPT", "ChatGPT desktop app.", "ok"),
    "notion.exe": ("app", "Notion", "Notion notes (Electron).", "ok"),
    "obsidian.exe": ("app", "Obsidian", "Obsidian notes (Electron).", "ok"),
    "figma.exe": ("app", "Figma", "Figma design (Electron).", "ok"),
    "thunderbird.exe": ("app", "Thunderbird", "Email client.", "ok"),

    # ------------------------------------------------------------ dev & terminals
    "claude.exe": ("dev", "Claude", "Anthropic's Claude - the desktop app or Claude Code. Hi, that's me.", "ok"),
    "python.exe": ("dev", "Python", "Python interpreter - running a script or tool.", "ok"),
    "pythonw.exe": ("dev", "Python (windowless)", "Python running a script without a window.", "ok"),
    "py.exe": ("dev", "Python launcher", "Python version launcher.", "ok"),
    "node.exe": ("dev", "Node.js", "JavaScript runtime - dev servers, build tools, CLIs.", "ok"),
    "bun.exe": ("dev", "Bun", "JavaScript runtime.", "ok"),
    "deno.exe": ("dev", "Deno", "JavaScript runtime.", "ok"),
    "code.exe": ("dev", "VS Code", "Visual Studio Code (Electron - many helper processes).", "ok"),
    "code - insiders.exe": ("dev", "VS Code Insiders", "Visual Studio Code Insiders.", "ok"),
    "cursor.exe": ("dev", "Cursor", "Cursor editor.", "ok"),
    "devenv.exe": ("dev", "Visual Studio", "Visual Studio IDE.", "ok"),
    "msbuild.exe": ("dev", "MSBuild", "Building .NET/C++ projects.", "ok"),
    "vbcscompiler.exe": ("dev", "C# compiler server", "Roslyn compiler server.", "ok"),
    "dotnet.exe": ("dev", ".NET", ".NET runtime / CLI.", "ok"),
    "git.exe": ("dev", "Git", "Git version control.", "ok"),
    "git-remote-https.exe": ("dev", "Git (HTTPS)", "Git talking to a remote over HTTPS.", "ok"),
    "bash.exe": ("dev", "Bash", "Bash shell (Git Bash or WSL).", "ok"),
    "sh.exe": ("dev", "sh", "POSIX shell (Git Bash).", "ok"),
    "mintty.exe": ("dev", "Git Bash terminal", "Git Bash window.", "ok"),
    "powershell.exe": ("dev", "Windows PowerShell", "PowerShell 5 - scripts & admin. Also a favourite tool of attackers.", "ok"),
    "pwsh.exe": ("dev", "PowerShell 7", "PowerShell 7.", "ok"),
    "cmd.exe": ("dev", "Command Prompt", "Classic command prompt.", "ok"),
    "windowsterminal.exe": ("dev", "Windows Terminal", "Windows Terminal.", "ok"),
    "wt.exe": ("dev", "Windows Terminal", "Windows Terminal launcher.", "ok"),
    "java.exe": ("dev", "Java", "Java runtime (Minecraft servers, IDEs, tools).", "ok"),
    "javaw.exe": ("dev", "Java (windowed)", "Java runtime - Minecraft and many desktop apps run on it.", "ok"),
    "idea64.exe": ("dev", "IntelliJ IDEA", "JetBrains IDE.", "ok"),
    "pycharm64.exe": ("dev", "PyCharm", "JetBrains IDE.", "ok"),
    "webstorm64.exe": ("dev", "WebStorm", "JetBrains IDE.", "ok"),
    "rider64.exe": ("dev", "Rider", "JetBrains IDE.", "ok"),
    "studio64.exe": ("dev", "Android Studio", "Android IDE.", "ok"),
    "sublime_text.exe": ("dev", "Sublime Text", "Text editor.", "ok"),
    "notepad++.exe": ("dev", "Notepad++", "Text editor.", "ok"),
    "ollama.exe": ("dev", "Ollama", "Runs local AI models. Heavy CPU/RAM while generating.", "ok"),
    "ollama app.exe": ("dev", "Ollama tray", "Ollama tray app.", "ok"),
    "wsl.exe": ("dev", "WSL", "Windows Subsystem for Linux.", "ok"),
    "wslhost.exe": ("dev", "WSL host", "WSL helper.", "ok"),
    "wslservice.exe": ("dev", "WSL service", "WSL service.", "sys"),
    "wslrelay.exe": ("dev", "WSL relay", "WSL port relay.", "ok"),
    "vmmem": ("dev", "WSL / VM memory", "Memory & CPU used by WSL2, Docker or Hyper-V virtual machines.", "sys"),
    "vmmemwsl": ("dev", "WSL memory", "Memory & CPU used by WSL2.", "sys"),
    "vmcompute.exe": ("dev", "Hyper-V Compute", "Hyper-V host compute service (WSL2/Docker).", "sys"),
    "vmwp.exe": ("dev", "Hyper-V worker", "Runs a virtual machine.", "sys"),
    "vmms.exe": ("dev", "Hyper-V manager", "Hyper-V Virtual Machine Management.", "sys"),
    "docker desktop.exe": ("dev", "Docker Desktop", "Docker Desktop UI.", "ok"),
    "com.docker.backend.exe": ("dev", "Docker backend", "Docker Desktop backend.", "ok"),
    "com.docker.service": ("dev", "Docker service", "Docker Desktop service.", "ok"),
    "dockerd.exe": ("dev", "Docker engine", "Docker daemon.", "ok"),
    "docker.exe": ("dev", "Docker CLI", "Docker command line.", "ok"),
    "postgres.exe": ("dev", "PostgreSQL", "Database server.", "ok"),
    "mysqld.exe": ("dev", "MySQL", "Database server.", "ok"),
    "mongod.exe": ("dev", "MongoDB", "Database server.", "ok"),
    "redis-server.exe": ("dev", "Redis", "In-memory database.", "ok"),
    "nginx.exe": ("dev", "nginx", "Web server.", "ok"),
    "httpd.exe": ("dev", "Apache", "Web server.", "ok"),
    "php.exe": ("dev", "PHP", "PHP runtime.", "ok"),
    "php-cgi.exe": ("dev", "PHP CGI", "PHP runtime.", "ok"),
    "ruby.exe": ("dev", "Ruby", "Ruby runtime.", "ok"),
    "go.exe": ("dev", "Go", "Go toolchain.", "ok"),
    "cargo.exe": ("dev", "Cargo", "Rust build tool.", "ok"),
    "rustc.exe": ("dev", "rustc", "Rust compiler.", "ok"),
    "conda.exe": ("dev", "Conda", "Python environment manager.", "ok"),
    # ssh family (also flagged 'ssh')
    "ssh.exe": ("dev", "SSH client", "An outgoing SSH session - this PC is logged into another machine.", "ok"),
    "sshd.exe": ("sec", "OpenSSH Server", "SSH SERVER - lets other machines log into this PC.", "ok"),
    "ssh-agent.exe": ("sec", "SSH Agent", "Holds your unlocked SSH keys in memory.", "ok"),
    "sftp.exe": ("dev", "SFTP client", "Secure file transfer session.", "ok"),
    "scp.exe": ("dev", "SCP client", "Secure copy in progress.", "ok"),
    "putty.exe": ("dev", "PuTTY", "SSH/Telnet client.", "ok"),
    "kitty.exe": ("dev", "KiTTY", "PuTTY fork - SSH client.", "ok"),
    "plink.exe": ("dev", "Plink", "PuTTY command-line SSH (often used by Git or tunnels).", "ok"),
    "pageant.exe": ("sec", "Pageant", "PuTTY's SSH key agent.", "ok"),
    "pscp.exe": ("dev", "PSCP", "PuTTY secure copy.", "ok"),
    "psftp.exe": ("dev", "PSFTP", "PuTTY SFTP.", "ok"),
    "winscp.exe": ("dev", "WinSCP", "SFTP/SCP file manager.", "ok"),
    "filezilla.exe": ("dev", "FileZilla", "FTP/SFTP client.", "ok"),
    "mobaxterm.exe": ("dev", "MobaXterm", "SSH/X11 terminal suite.", "ok"),
    "termius.exe": ("dev", "Termius", "SSH client.", "ok"),
    "bvssh.exe": ("dev", "Bitvise SSH", "Bitvise SSH client.", "ok"),

    # ------------------------------------------------------------ remote access (flagged 'rat')
    "anydesk.exe": ("app", "AnyDesk", "REMOTE ACCESS tool - someone with your ID/password can control this PC.", "ok"),
    "teamviewer.exe": ("app", "TeamViewer", "REMOTE ACCESS tool - lets others control this PC.", "ok"),
    "teamviewer_service.exe": ("app", "TeamViewer service", "TeamViewer background service - accepts remote sessions even when the app is closed.", "ok"),
    "tv_w32.exe": ("app", "TeamViewer helper", "TeamViewer helper.", "ok"),
    "tv_x64.exe": ("app", "TeamViewer helper", "TeamViewer helper.", "ok"),
    "rustdesk.exe": ("app", "RustDesk", "REMOTE ACCESS tool.", "ok"),
    "winvnc.exe": ("app", "VNC server", "REMOTE SCREEN server (VNC).", "ok"),
    "tvnserver.exe": ("app", "TightVNC server", "REMOTE SCREEN server (VNC).", "ok"),
    "vncserver.exe": ("app", "VNC server", "REMOTE SCREEN server (VNC).", "ok"),
    "uvnc_service.exe": ("app", "UltraVNC", "REMOTE SCREEN server (VNC).", "ok"),
    "screenconnect.clientservice.exe": ("app", "ScreenConnect", "REMOTE ACCESS agent (ConnectWise) - often used by IT shops AND scammers.", "ok"),
    "screenconnect.windowsclient.exe": ("app", "ScreenConnect", "REMOTE ACCESS agent (ConnectWise).", "ok"),
    "splashtopstreamer.exe": ("app", "Splashtop Streamer", "REMOTE ACCESS server.", "ok"),
    "srservice.exe": ("app", "Splashtop service", "REMOTE ACCESS service.", "ok"),
    "logmein.exe": ("app", "LogMeIn", "REMOTE ACCESS tool.", "ok"),
    "lmiguardiansvc.exe": ("app", "LogMeIn Guardian", "REMOTE ACCESS service.", "ok"),
    "ammyy_admin.exe": ("app", "Ammyy Admin", "REMOTE ACCESS tool - widely abused by scammers.", "ok"),
    "rserver3.exe": ("app", "Radmin Server", "REMOTE ACCESS server.", "ok"),
    "rutserv.exe": ("app", "Remote Utilities", "REMOTE ACCESS host - abused as a RAT.", "ok"),
    "rfusclient.exe": ("app", "Remote Utilities", "REMOTE ACCESS host.", "ok"),
    "parsecd.exe": ("app", "Parsec", "Remote desktop / game streaming.", "ok"),
    "remoting_host.exe": ("app", "Chrome Remote Desktop", "REMOTE ACCESS host.", "ok"),
    "ateraagent.exe": ("app", "Atera agent", "IT remote-management agent - leftover from a previous owner's IT?", "ok"),
    "meshagent.exe": ("app", "MeshCentral agent", "REMOTE MANAGEMENT agent.", "ok"),
    "dwagent.exe": ("app", "DWService agent", "REMOTE ACCESS agent.", "ok"),
    "supremo.exe": ("app", "Supremo", "REMOTE ACCESS tool.", "ok"),
    "mstsc.exe": ("app", "Remote Desktop client", "You are connecting to another PC over RDP.", "ok"),
    "rdpclip.exe": ("svc", "RDP clipboard", "Clipboard sync for an active Remote Desktop session INTO this PC.", "ok"),
}

SSH_TOOLS = {
    "ssh.exe", "sshd.exe", "ssh-agent.exe", "sftp.exe", "scp.exe", "putty.exe", "kitty.exe", "plink.exe",
    "pageant.exe", "pscp.exe", "psftp.exe", "winscp.exe", "filezilla.exe", "mobaxterm.exe", "termius.exe",
    "bvssh.exe", "ssh-add.exe", "ssh-keygen.exe",
}

REMOTE_ACCESS = {
    "anydesk.exe", "teamviewer.exe", "teamviewer_service.exe", "tv_w32.exe", "tv_x64.exe", "rustdesk.exe",
    "winvnc.exe", "tvnserver.exe", "vncserver.exe", "uvnc_service.exe", "screenconnect.clientservice.exe",
    "screenconnect.windowsclient.exe", "splashtopstreamer.exe", "srservice.exe", "logmein.exe",
    "lmiguardiansvc.exe", "ammyy_admin.exe", "rserver3.exe", "rutserv.exe", "rfusclient.exe", "parsecd.exe",
    "remoting_host.exe", "ateraagent.exe", "meshagent.exe", "dwagent.exe", "supremo.exe",
}

# VPN apps are hands-off: Full Sight never stops, blocks, quarantines or uninstalls them, and their traffic never raises
# an alert. Cutting a VPN can lock you out of your own remote access, and mesh VPNs need their peer-to-peer port open.
VPN_PROCS = {
    "tailscaled.exe", "tailscale-ipn.exe", "tailscale.exe", "zerotier-one_x64.exe", "zerotier-one_x86.exe", "zerotier_desktop_ui.exe",
    "wireguard.exe", "openvpn.exe", "openvpnserv.exe", "openvpnserv2.exe", "openvpn-gui.exe", "openvpnconnect.exe",
    "nordvpn.exe", "nordvpn-service.exe", "protonvpn.exe", "protonvpnservice.exe", "protonvpn.wireguardservice.exe",
    "expressvpn.exe", "expressvpnd.exe", "mullvad-daemon.exe", "mullvad vpn.exe", "surfshark.exe", "surfshark.service.exe",
    "windscribe.exe", "windscribeservice.exe", "pia-client.exe", "pia-service.exe", "warp-svc.exe", "cloudflare warp.exe",
    "netbird.exe", "netbird-ui.exe", "twingate.exe", "twingate.service.exe", "pangps.exe", "pangpa.exe", "vpnagent.exe", "vpnui.exe",
}
VPN_TOOLS = VPN_PROCS | {"tor.exe"}
# The same VPNs by name, for folders, services, installed-app names and arguments (matched anywhere in the text).
VPN_RE = re.compile(r"tailscale|zerotier|wireguard|wintun|openvpn|nordvpn|nordlynx|protonvpn|expressvpn|mullvad|surfshark|windscribe|"
                    r"private ?internet ?access|netbird|twingate|cloudflare ?warp|warp-svc|globalprotect|pangp|anyconnect|vpnagent|"
                    r"cisco secure client|forticlient", re.I)
# Antivirus: never quarantined or uninstalled by Full Sight, and its folders are never called leftovers (use the vendor's
# own removal tool - antivirus leaves drivers behind that a plain delete can't remove safely). Short names have to stand
# alone, so "reset" is not ESET.
AV_RE = re.compile(r"bitdefender|kaspersky|norton|avast|avira|malwarebytes|mcafee|sophos|trend ?micro|webroot|f-secure|"
                   r"panda (security|dome)|comodo|emsisoft|(windows|microsoft) defender|(?<![a-z])(eset|avg|g ?data)(?![a-z])", re.I)
# VPN network adapters (NetBIOS fixes leave them alone) - a PowerShell -match pattern
VPN_ADAPTERS = ("Tailscale|Wintun|WireGuard|ZeroTier|TAP-Windows|OpenVPN|NordLynx|Mullvad|ProtonVPN|Windscribe|Surfshark|NetBird|"
                "Cloudflare WARP|Twingate|PANGP|AnyConnect|Cisco Secure|Fortinet|Private Internet Access")

# "Living off the land" binaries - legit Windows tools attackers abuse.
LOLBINS = {
    "powershell.exe", "pwsh.exe", "cmd.exe", "wscript.exe", "cscript.exe", "mshta.exe", "rundll32.exe",
    "regsvr32.exe", "certutil.exe", "bitsadmin.exe", "msbuild.exe", "installutil.exe", "wmic.exe",
}

P2P_APPS = {"qbittorrent.exe", "utorrent.exe", "bittorrent.exe", "transmission-qt.exe", "steam.exe", "spotify.exe",
            "stremio-runtime.exe"}
# Hands-off: Full Sight shows them but never alerts on, blocks or changes them.
HANDS_OFF = VPN_PROCS
_PF = tuple(os.path.normcase(os.environ[v]).rstrip("\\") + "\\" for v in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432") if os.environ.get(v))
_ZT = os.path.normcase(os.environ.get("ProgramData", r"C:\ProgramData")).rstrip("\\") + "\\zerotier\\"


def hands_off(name, exe=None) -> bool:
    """A VPN app Full Sight never touches. Matched by name - and, when the program's path is known, only where VPNs
    install (Program Files; ZeroTier's service lives in ProgramData\\ZeroTier), so a program can't get waved through just
    by borrowing a VPN's file name."""
    if str(name or "").lower() not in HANDS_OFF:
        return False
    if not exe:
        return True
    low = os.path.normcase(str(exe))
    return low.startswith(_PF) or low.startswith(_ZT)


def vpn_app(text) -> bool:
    return bool(text) and VPN_RE.search(str(text)) is not None


def av_app(text) -> bool:
    return bool(text) and AV_RE.search(str(text)) is not None

CRITICAL_NAMES = {n for n, v in P.items() if v[3] == "crit"}

# Names that must live in the Windows folder. Anything else wearing these names is a disguise.
MASQUERADE = {
    "svchost.exe", "lsass.exe", "csrss.exe", "smss.exe", "wininit.exe", "winlogon.exe", "services.exe",
    "taskhostw.exe", "dwm.exe", "conhost.exe", "spoolsv.exe", "runtimebroker.exe", "dllhost.exe", "sihost.exe",
    "fontdrvhost.exe", "ctfmon.exe", "lsaiso.exe", "searchindexer.exe", "wmiprvse.exe", "audiodg.exe",
    "userinit.exe", "rundll32.exe", "taskmgr.exe", "explorer.exe", "regsvr32.exe", "mshta.exe",
}

SUSPICIOUS_DIRS = (
    ("\\appdata\\local\\temp\\", "med", "a Temp folder"),
    ("\\windows\\temp\\", "med", "the Windows Temp folder"),
    ("\\$recycle.bin\\", "high", "the Recycle Bin"),
    ("\\users\\public\\", "med", "the Public user folder"),
    ("\\programdata\\temp", "med", "a ProgramData temp folder"),
    ("\\start menu\\programs\\startup\\", "med", "a Startup folder"),
    ("\\downloads\\", "info", "your Downloads folder"),
)

# Boss titles for the "boss fight" card - pure fun.
BOSS_TITLES = {
    "web": "the Tab Hoarder", "upd": "the Patch Bringer", "sec": "the Ever-Watcher", "core": "the Ancient Kernel",
    "app": "the Attention Thief", "svc": "the Daemon Lord", "dev": "the Code Golem", "other": "the Nameless One",
}

# ------------------------------------------------------------------ ports
# port -> (service, what it is, risk if reachable from the network)
PORTS = {
    7: ("Echo", "Ancient echo test service.", "med"),
    20: ("FTP data", "Old unencrypted file transfer.", "high"),
    21: ("FTP", "Unencrypted file transfer - passwords travel in plain text.", "high"),
    22: ("SSH", "Secure Shell remote login. Open = this PC accepts SSH logins.", "high"),
    23: ("Telnet", "Ancient, unencrypted remote login. Should never be open.", "high"),
    25: ("SMTP", "Email relay.", "med"),
    53: ("DNS", "Domain-name lookups.", "med"),
    67: ("DHCP server", "Hands out IP addresses (usually your router's job).", "med"),
    68: ("DHCP client", "Receives an IP address from your router.", "low"),
    69: ("TFTP", "Trivial file transfer, no authentication.", "high"),
    80: ("HTTP", "Plain (unencrypted) web.", "med"),
    88: ("Kerberos", "Domain authentication.", "med"),
    110: ("POP3", "Old email download.", "med"),
    123: ("NTP", "Clock sync (Windows Time).", "low"),
    135: ("MS-RPC", "Windows Remote Procedure Call endpoint mapper. Normal on Windows; never expose it to the internet.", "med"),
    137: ("NetBIOS name", "Legacy Windows network naming. Normal on a home LAN.", "low"),
    138: ("NetBIOS datagram", "Legacy Windows network browsing.", "low"),
    139: ("NetBIOS session", "Legacy Windows file sharing.", "med"),
    143: ("IMAP", "Email (unencrypted).", "med"),
    161: ("SNMP", "Device monitoring; often weakly protected.", "med"),
    389: ("LDAP", "Directory service.", "med"),
    443: ("HTTPS", "Encrypted web - the internet's main road.", "low"),
    445: ("SMB", "Windows file & printer sharing. Fine on a home LAN; never forward it to the internet (WannaCry spread this way).", "high"),
    465: ("SMTPS", "Encrypted email sending.", "low"),
    500: ("IKE / IPsec", "VPN key exchange.", "low"),
    514: ("Syslog", "Log shipping.", "med"),
    554: ("RTSP", "Video streaming (IP cameras).", "med"),
    587: ("SMTP submission", "Email sending.", "low"),
    623: ("Intel AMT / IPMI", "Out-of-band remote management (Intel AMT / ASF-RMCP). Lets an admin manage the PC remotely, even below Windows.", "high"),
    664: ("Intel AMT (TLS)", "Secure out-of-band remote management (ASF).", "high"),
    631: ("IPP", "Internet printing.", "low"),
    636: ("LDAPS", "Encrypted directory service.", "low"),
    853: ("DNS over TLS", "Encrypted DNS.", "low"),
    993: ("IMAPS", "Encrypted email.", "low"),
    995: ("POP3S", "Encrypted email.", "low"),
    1080: ("SOCKS proxy", "Proxy server - can relay other people's traffic.", "high"),
    1194: ("OpenVPN", "OpenVPN tunnel.", "low"),
    1433: ("MS SQL", "SQL Server database.", "high"),
    1434: ("MS SQL browser", "SQL Server discovery.", "med"),
    1723: ("PPTP", "Obsolete, broken VPN protocol.", "high"),
    1883: ("MQTT", "IoT messaging.", "med"),
    1900: ("SSDP / UPnP", "Discovery for smart TVs, consoles & media players. Normal on a home LAN.", "low"),
    1984: ("Full Sight", "This dashboard. It only listens on localhost.", "low"),
    2049: ("NFS", "Network file system.", "high"),
    2179: ("Hyper-V console", "Hyper-V VM connect.", "med"),
    2869: ("UPnP events", "Windows network discovery.", "low"),
    3000: ("Dev server", "Common port for Node/React dev servers.", "med"),
    3306: ("MySQL", "Database server.", "high"),
    3389: ("RDP", "Remote Desktop - full control of this PC over the network. Brute-forced constantly when exposed.", "high"),
    3478: ("STUN/TURN", "Voice & video call NAT traversal (Discord, Teams, games).", "low"),
    3544: ("Teredo", "IPv6-over-IPv4 tunnelling.", "low"),
    3702: ("WS-Discovery", "Windows device discovery (printers, scanners).", "low"),
    4444: ("4444", "Default port of Metasploit reverse shells. Suspicious if something listens here.", "high"),
    4500: ("IPsec NAT-T", "VPN traffic.", "low"),
    5000: ("UPnP / dev", "UPnP or a dev server (Flask's default).", "med"),
    5040: ("CDP service", "Windows Connected Devices Platform (Nearby Sharing, Phone Link).", "low"),
    5222: ("XMPP", "Chat protocol.", "low"),
    5228: ("Google FCM", "Google push notifications.", "low"),
    5353: ("mDNS", "Zero-config discovery (Bonjour, Chrome casting, printers).", "low"),
    5355: ("LLMNR", "Windows local name lookup - abused by attackers on shared Wi-Fi.", "low"),
    5357: ("WSDAPI", "Windows network discovery (printers, devices).", "low"),
    5432: ("PostgreSQL", "Database server.", "high"),
    5900: ("VNC", "Remote screen control. Dangerous if exposed without a strong password.", "high"),
    5938: ("TeamViewer", "TeamViewer remote access.", "med"),
    5985: ("WinRM", "PowerShell remoting - run commands on this PC remotely.", "high"),
    5986: ("WinRM (HTTPS)", "PowerShell remoting over TLS.", "high"),
    6379: ("Redis", "In-memory database - often left wide open.", "high"),
    6568: ("AnyDesk", "AnyDesk remote access.", "med"),
    6667: ("IRC", "Chat protocol historically used by botnets.", "high"),
    6881: ("BitTorrent", "Torrent peer port.", "med"),
    7680: ("Delivery Optimization", "Windows Update peer sharing - your PC may upload updates to others.", "low"),
    8000: ("HTTP alt / dev", "Dev or alternative web server.", "med"),
    8008: ("HTTP alt", "Alternative web port (Chromecast).", "med"),
    8080: ("HTTP proxy / dev", "Web proxy or dev server.", "med"),
    8081: ("HTTP alt", "Alternative web port.", "med"),
    8384: ("Syncthing", "Syncthing web UI.", "med"),
    8443: ("HTTPS alt", "Alternative HTTPS port.", "med"),
    8888: ("HTTP alt / Jupyter", "Jupyter or another dev server.", "med"),
    9000: ("Dev / PHP-FPM", "Various dev tools.", "med"),
    9100: ("Printer (RAW)", "Network printing.", "med"),
    9200: ("Elasticsearch", "Search database - often left open.", "high"),
    9993: ("ZeroTier", "ZeroTier peer-to-peer.", "low"),
    11211: ("memcached", "Cache server - abused for DDoS when exposed.", "high"),
    16992: ("Intel AMT", "Intel vPro remote management. Should be off unless you manage this PC remotely.", "high"),
    16993: ("Intel AMT (TLS)", "Intel vPro remote management.", "high"),
    19302: ("Google STUN", "Google Meet / WebRTC NAT traversal.", "low"),
    27017: ("MongoDB", "Database - often left open.", "high"),
    27036: ("Steam", "Steam in-home streaming / LAN discovery.", "low"),
    31337: ("31337", "The 'elite' port - classic backdoor (Back Orifice). Suspicious.", "high"),
    41641: ("Tailscale", "Tailscale WireGuard peer-to-peer.", "low"),
    51820: ("WireGuard", "WireGuard VPN.", "low"),
}

# The dynamic RPC range where core Windows services listen. Normal.
WINDOWS_RPC_RANGE = range(49664, 49700)

# Ports a stock Windows PC opens on its own (so they're not "alarming" by themselves).
WINDOWS_DEFAULT = {135, 137, 138, 139, 445, 5040, 5050, 7680, 1900, 5353, 5355, 5357, 3702, 2869, 123, 500, 4500, 68, 3544}


def lookup(lname: str):
    return P.get(lname)


def port_info(port: int):
    if port in PORTS:
        return PORTS[port]
    if port in WINDOWS_RPC_RANGE:
        return ("Windows RPC", "Core Windows services (lsass, services, scheduler, event log) listen in this range. Normal.", "low")
    return None


# ------------------------------------------------------------ service accounts & svchost groups
ACCOUNT_NOTE = {"SYSTEM": "full control of the PC", "LocalService": "a deliberately weak account, anonymous on your network",
                "NetworkService": "a deliberately weak account that uses this PC's identity on the network",
                "you": "your own account"}


def group_note(grp: str | None) -> str:
    g = (grp or "").lower()
    if "nonetwork" in g:
        return " - Windows blocks this group from using the network at all"
    if "networkrestricted" in g:
        return " - its network access is locked down by Windows"
    if "noimpersonation" in g:
        return " - it can't borrow other accounts' rights"
    return ""


# ------------------------------------------------------------ what each copy of a multi-process app is doing
# Browsers and Electron apps split themselves into many processes; the command line says which job each one has.
CHROMIUM_APPS = {"msedge.exe", "chrome.exe", "brave.exe", "opera.exe", "vivaldi.exe", "discord.exe", "spotify.exe", "code.exe",
                 "slack.exe", "ms-teams.exe", "teams.exe", "steamwebhelper.exe", "obsidian.exe", "notion.exe", "signal.exe",
                 "electron.exe", "epicwebhelper.exe", "figma.exe", "postman.exe", "githubdesktop.exe", "cursor.exe", "claude.exe",
                 "qtwebengineprocess.exe", "cefsharp.browsersubprocess.exe", "whatsapp.exe"}
BROWSERS = {"msedge.exe", "chrome.exe", "brave.exe", "opera.exe", "vivaldi.exe", "firefox.exe"}
UTILITY = {
    "network.mojom.NetworkService": "network", "storage.mojom.StorageService": "storage", "audio.mojom.AudioService": "audio",
    "video_capture.mojom.VideoCaptureService": "camera / screen capture", "data_decoder.mojom.DataDecoderService": "data decoder",
    "chrome.mojom.UtilWin": "Windows helper", "proxy_resolver.mojom.ProxyResolverFactory": "proxy resolver",
    "media.mojom.MediaFoundationServiceBroker": "protected video (DRM)", "media.mojom.CdmServiceBroker": "protected video (DRM)",
    "printing.mojom.PrintBackendService": "printing", "unzip.mojom.Unzipper": "unzipper", "quarantine.mojom.Quarantine": "download scanner",
    "on_device_model.mojom.OnDeviceModelService": "on-device AI", "screen_ai.mojom.ScreenAIService": "screen-reading AI",
    "tracing.mojom.TracingService": "tracing", "patch.mojom.FilePatcher": "updater", "device.mojom.XRDeviceService": "VR",
    "edge_search_indexer.mojom.SearchIndexerInterfaceBroker": "history indexer",
}
FIREFOX = {"tab": "tab / page", "gpu": "GPU", "rdd": "video decoding", "socket": "network", "utility": "helper",
           "gmplugin": "protected video (DRM)", "forkserver": "launcher", "vr": "VR"}
SCRIPT_HOSTS = {"python.exe", "pythonw.exe", "py.exe", "node.exe", "deno.exe", "bun.exe", "ruby.exe", "perl.exe", "php.exe",
                "wscript.exe", "cscript.exe", "java.exe", "javaw.exe"}
_SKIP_NEXT = {"-x", "-w", "-q", "-cp", "-classpath", "--class-path", "-p", "--module-path", "-r", "--require", "--import", "--loader"}
_com: dict = {}


def _after(argv: list, *names: str):
    low = [a.lower() for a in argv]
    for n in names:
        if n in low and low.index(n) + 1 < len(argv):
            return argv[low.index(n) + 1]
    return None


def _com_name(clsid: str):
    if clsid not in _com:
        import winreg
        _com[clsid] = None
        for path in (rf"AppID\{clsid}", rf"CLSID\{clsid}"):
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, path) as k:
                    v = winreg.QueryValueEx(k, "")[0]
                if v:
                    _com[clsid] = str(v)
                    break
            except OSError:
                pass
    return _com[clsid]


def _short(s: str, n: int = 48) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "…"


def role(lname: str, argv: list | None, parent: str | None = None) -> str | None:
    """A few words on what THIS copy of a program is doing: GPU, tab / page, server.py, console for git.exe."""
    if lname == "conhost.exe":
        return f"console for {parent}" if parent else "console window"
    if not argv:
        return None
    joined = " ".join(argv)
    host = None
    if lname == "msedgewebview2.exe":
        w = re.search(r"--webview-exe-name=([^\s\"]+)", joined)
        host = w.group(1) if w else None
    t = re.search(r"--type=([\w-]+)", joined)
    if t:
        k = t.group(1)
        if k == "renderer":
            r = "extension" if "--extension-process" in joined else "tab / page" if lname in BROWSERS else "window"
        elif k == "gpu-process":
            r = "GPU"
        elif k == "utility":
            u = re.search(r"--utility-sub-type=([\w.]+)", joined)
            sub = u.group(1) if u else ""
            r = UTILITY.get(sub) or ("helper: " + sub.split(".")[0].replace("_", " ") if sub else "helper")
        elif k.startswith("crashpad"):
            r = "crash reporter"
        else:
            r = k.replace("-", " ")
        return f"{host}: {r}" if host else r
    if host:
        return f"web view for {host}"
    if lname == "firefox.exe":
        return FIREFOX.get(argv[-1].lower(), "helper") if "-contentproc" in argv else "main"
    if lname in CHROMIUM_APPS:
        return "main"
    if lname in SCRIPT_HOSTS:
        args, i = argv[1:], 0
        while i < len(args):
            a, al = args[i], args[i].lower()
            if lname.startswith("py") and a == "-m" and i + 1 < len(args):
                return "module " + args[i + 1]
            if lname.startswith("py") and a == "-c":
                return "inline code"
            if lname.startswith("java") and al == "-jar" and i + 1 < len(args):
                return os.path.basename(args[i + 1])
            if al in _SKIP_NEXT:
                i += 2
                continue
            if a.startswith(("-", "//")) or (lname in ("deno.exe", "bun.exe") and al in ("run", "x", "task")):
                i += 1
                continue
            return os.path.basename(a.rstrip("\\/")) or a
        return None
    if lname in ("powershell.exe", "pwsh.exe", "powershell_ise.exe"):
        low = [a.lower() for a in argv]
        hidden = " (hidden window)" if "hidden" in low else ""
        if any(f in low for f in ("-encodedcommand", "-enc", "-ec", "-e", "-en", "-enco")):
            return "ENCODED command" + hidden
        f = _after(argv, "-file", "-f")
        if f:
            return os.path.basename(f) + hidden
        c = _after(argv, "-command", "-c")
        return ("command: " + _short(c) + hidden) if c else ("interactive" if len(argv) <= 2 else None)
    if lname == "cmd.exe":
        low = [a.lower() for a in argv]
        for f in ("/c", "/k", "/r"):
            if f in low:
                return "runs: " + _short(" ".join(argv[low.index(f) + 1:]))
        return "command prompt"
    if lname in ("rundll32.exe", "regsvr32.exe", "mshta.exe") and len(argv) > 1:
        return _short(os.path.basename(argv[1].strip('"')), 60)
    if lname == "dllhost.exe":
        c = re.search(r"/processid:(\{[0-9a-f-]+\})", joined, re.I)
        if c:
            n = _com_name(c.group(1))
            return f"COM: {_short(n, 40)}" if n else "COM helper"
        return None
    if lname == "backgroundtaskhost.exe":
        return "background task"
    if lname == "msiexec.exe":
        low = [a.lower() for a in argv]
        if "/v" in low:
            return "installer service"
        f = _after(argv, "/i", "/package")
        if f:
            return "installing " + os.path.basename(f)
        f = _after(argv, "/x", "/uninstall")
        return ("removing " + os.path.basename(f)) if f else None
    if lname == "explorer.exe" and any(a.lower().startswith("/factory") for a in argv):
        return "folder windows"
    return None
