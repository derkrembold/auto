# PROCESS

Wie Autor, Claude, Codex und externe Mitarbeiter (z.B. Studenten)
zusammenarbeiten. Verbindlich für alle.

## Beteiligte

* **Autor** — trifft die Entscheidungen, gibt Freigaben.
* **Claude** — arbeitet Punkte ab, lässt Codex reviewen, postet dessen
  Befund, mergt nach Freigabe.
* **Codex** — reviewt, schreibt nie direkt auf GitHub (siehe unten).
* **Mitarbeiter/Studenten** — eigener GitHub-Account, arbeiten über
  eigene Branches + Pull Requests.

## Es gibt nur eine Ablage: GitHub

Issues, Pull Requests, Kommentare, Project Board:
[View 1 · Auto](https://github.com/users/derkrembold/projects/2).
Keine separate Kommunikationsdatei mehr.

**Historie (bis 2026-10-24):** Es gab zusätzlich `issues/I-000N.md`-
Dateien als Kommunikationskanal zwischen Claude und Codex, mit einem
`review`-Feld als Codex' einzigem Schreibrecht. Aufgegeben, weil der
eigentliche Adressat eines Befunds — der Autor der jeweiligen Änderung,
inzwischen oft ein Mitarbeiter, nicht mehr nur Claude — diese lokalen
Dateien ohnehin nie liest, nur GitHub. Die Datei war ein unnötiger
Zwischenschritt, der zudem real nicht zuverlässig committet wurde
(mehrere Dateien blieben nur lokal, nie in der Git-Historie). Die noch
vorhandenen `issues/I-0012.md`/`I-0022.md` sind reine historische
Aufzeichnung der Pilotphase, werden nicht weiter gepflegt.

## Status — GitHub ist die einzige Quelle der Wahrheit

Issue-Status (offen/geschlossen) + Project-Board-Spalte (`Todo` /
`In Progress` / `Done`) sind jetzt nicht nur der Status, sondern auch
der komplette Inhalt — es gibt keine zweite Datei mehr, die etwas
anderes sagen könnte.

## Branches

* **`develop`** ist der laufende Arbeitsbranch für alle. **`main`** ist
  der zuletzt freigegebene, stabile Stand — wird nur bei abgeschlossenen
  Meilensteinen von `develop` aktualisiert, nicht laufend.
* Mitarbeiter/Studenten arbeiten auf einem eigenen Branch und stellen
  einen Pull Request gegen `develop`.
* Claude arbeitet bei eigenen (kleineren) Änderungen weiterhin direkt
  auf `develop`, ohne eigenen Branch/PR — kein PR-Umweg für die eigene
  Arbeit. Gilt nicht für Pull Requests von Mitarbeitern — die bleiben
  echte PRs, bis sie gemergt werden.

*(Branch-Strategie und Merge-Freigabe hier sind mein Vorschlag, passend
zum bereits beobachteten Verhalten — noch nicht explizit vom Autor
bestätigt. Bei Widerspruch einfach korrigieren.)*

## Codex-Review

* Codex wird lokal über die `codex`-CLI aufgerufen (liest automatisch
  `AGENTS.md`), gegen den Diff eines Pull Requests oder Branches.
* Codex hat **keinen eigenen GitHub-Zugang** und schreibt nie selbst
  dorthin. Claude führt den Review aus und postet Codex' Befund
  **unverändert** als Kommentar auf den jeweiligen Pull Request (oder
  das Issue, falls noch kein PR existiert) — via `gh pr comment` /
  `gh issue comment`.
* Findet Codex nichts, wird das genauso als Kommentar festgehalten
  ("nichts gefunden") — ein fehlender Kommentar ist nicht dasselbe wie
  ein geprüfter, leerer Befund.
* Teil der Aufgabe: sinnvolle neue Testfälle vorschlagen, wenn eine
  Änderung Verhalten einführt, das bisher nicht (oder nicht mehr
  korrekt) abgedeckt ist. Codex schreibt selbst keine Testdateien.

## Ablauf

1. Ein Pull Request wird gegen `develop` gestellt (von einem
   Mitarbeiter, oder von Claude für größere/diskutierte Änderungen).
   Claude setzt in GitHub `In Progress`.
2. Claude lässt Codex über den PR-Diff laufen und postet den Befund als
   Kommentar auf den PR.
3. Autor und der PR-Autor (Claude oder Mitarbeiter) besprechen die
   Befunde, adressieren sie im selben PR (weitere Commits auf
   demselben Branch).
4. Nach Freigabe durch den Autor mergt Claude den PR nach `develop`,
   das Issue wird in GitHub geschlossen (`In Progress` → `Done`).

Ein Befund verschwindet damit nie, ohne dass der Autor ihn gesehen hat
— er steht öffentlich auf dem PR/Issue, nicht in einer Datei, die
jemand übersehen könnte.

## Wer darf was

|                        | GitHub (Issues/PRs/Kommentare)        | Branch/PR                          | Code/Skripte      | Merge            |
| ---------------------- | -------------------------------------- | ----------------------------------- | ------------------ | ---------------- |
| Autor                  | alles                                  | alles                                | alles              | ja               |
| Claude                 | alles (inkl. Codex' Befund posten)     | eigener Branch optional, meist direkt auf `develop` | alles | ja, nach Ansage des Autors |
| Codex                  | **nichts direkt** — nur über Claude    | nein                                 | nein, nur lesen    | nein             |
| Mitarbeiter/Studenten  | eigene Issues/PRs/Kommentare           | eigener Branch + PR                  | eigener Branch     | nein             |
