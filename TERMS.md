# Full Sight terms

Plain-language terms for Full Sight, free software by Sletcher Systems. The MIT License in [LICENSE](LICENSE) is the
legal part, and the installer shows it under these terms.

## The deal

- Full Sight is free. There's no account, subscription, advert or telemetry.
- You use it at your own risk. It comes with no warranty, and Sletcher Systems isn't liable if something goes wrong.
  The MIT License says this formally.

## What it does on your PC

- It reads what's happening on this PC: processes, connections, services, start-up items, disk use and Windows' own
  security settings. All of that stays on this PC.
- It runs a small web server for its dashboard on 127.0.0.1, which only this PC can reach.
- It changes nothing until you confirm. Every fix is written to CHANGES. Most fixes can be undone with one click, and
  the few that can't are marked ONE-WAY before you confirm.
- It asks for admin rights so it can see everything and apply fixes. Say No and it runs in LIMITED mode.

## What leaves your PC

Nothing about you or your files leaves this PC. Full Sight sends only these:

- pings to your router, Cloudflare (1.1.1.1) and Google DNS (8.8.8.8), for the PING card;
- reverse-DNS lookups through your normal DNS server, to put names to the addresses your PC talks to;
- only when you click them:
  - a VirusTotal check: your browser opens VirusTotal with the file's SHA-256 fingerprint, and the file itself never
    leaves;
  - sites you open in the Safe Room.

## Name and logo

You can use, change and share Full Sight's code under the MIT License. The Sletcher Systems name and its keystone logo
are the company's marks, and that licence doesn't cover them. If you share a changed version, give it a name of its
own.
