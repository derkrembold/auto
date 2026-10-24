# PROCESS

Wie Autor, Claude, Codex und externe Mitarbeiter (z.B. Studenten)
zusammenarbeiten. Verbindlich für alle.

## Beteiligte

* **Autor** — trifft die Entscheidungen, gibt Freigaben, **koordiniert
  Codex selbst** (entscheidet, wann reviewt wird, spricht direkt mit
  Codex).
* **Claude** — arbeitet Punkte ab, mergt nach Freigabe, liefert dem
  Autor auf Wunsch die genaue Referenz (PR-Nummer/Branch/Commit) für
  einen Codex-Review und postet dessen Befund auf GitHub, wenn der
  Autor das so möchte. **Ruft Codex nie von sich aus auf** — das ist
  die Aufgabe des Autors.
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
* Claude mergt Studenten-PRs nach `develop`, immer erst nach expliziter
  Freigabe des Autors — gleiches Prinzip wie Commit/Push.

## Codex-Review

* **Die Koordination mit Codex liegt beim Autor**, nicht bei Claude —
  der Autor entscheidet, wann reviewt wird, und spricht direkt mit
  Codex (lokal über die `codex`-CLI, liest automatisch `AGENTS.md`).
  Claude ruft Codex nicht von sich aus auf.
* Claude schlägt einen Review-Zeitpunkt vor, wenn es sinnvoll
  erscheint, oder liefert auf Anfrage die genaue Referenz (PR-Nummer,
  Branch, Commit-Hash) für den Review — damit immer klar ist, welcher
  Stand geprüft wurde.
* Codex hat **keinen eigenen GitHub-Zugang** und schreibt nie selbst
  dorthin. Wer Codex' Befund vorliegen hat (Autor oder Claude) postet
  ihn **unverändert** als Kommentar auf den jeweiligen Pull Request
  (oder das Issue, falls noch kein PR existiert) — via `gh pr comment`
  / `gh issue comment`. Claude übernimmt das Posten, wenn der Autor es
  so möchte.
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
2. Der Autor entscheidet (ggf. auf Claudes Vorschlag), wann Codex den
   PR-Diff reviewt, und spricht selbst mit Codex. Der Befund wird als
   Kommentar auf den PR gepostet (vom Autor, oder von Claude auf
   Wunsch).
3. Autor und der PR-Autor (Claude oder Mitarbeiter) besprechen die
   Befunde, adressieren sie im selben PR (weitere Commits auf
   demselben Branch).
4. Nach Freigabe durch den Autor mergt Claude den PR nach `develop`,
   das Issue wird in GitHub geschlossen (`In Progress` → `Done`).

Ein Befund verschwindet damit nie, ohne dass der Autor ihn gesehen hat
— er steht öffentlich auf dem PR/Issue, nicht in einer Datei, die
jemand übersehen könnte.

## Wer darf was

|                        | GitHub (Issues/PRs/Kommentare)        | Branch/PR                          | Code/Skripte      | Merge            | Codex aufrufen           |
| ---------------------- | -------------------------------------- | ----------------------------------- | ------------------ | ---------------- | ------------------------ |
| Autor                  | alles                                  | alles                                | alles              | ja               | ja — koordiniert Codex   |
| Claude                 | alles (postet Codex' Befund auf Wunsch des Autors) | eigener Branch optional, meist direkt auf `develop` | alles | ja, nach Ansage des Autors | **nein** — nur auf explizite Ansage des Autors im selben Zug |
| Codex                  | **nichts direkt** — nur über Autor/Claude | nein                              | nein, nur lesen    | nein             | —                        |
| Mitarbeiter/Studenten  | eigene Issues/PRs/Kommentare           | eigener Branch + PR                  | eigener Branch     | nein             | nein                     |
