CLAUDE WORK BACKUP + FILE LIFE MAP
==================================

One tool, one install. Claude Code starts it on this laptop when a session starts, after
every reply, and when a session ends. Each run does two things:
  1. Copies every folder where Claude keeps work into Documents\Claude Archive\Auto backup,
     and writes down every copy it makes.
  2. Rebuilds the File life map from Claude's transcripts and that record of copies, so every
     file's story runs from the moment it was made to its latest backed-up copy.
When Claude isn't running, nothing runs: no timer, no Windows schedule, nothing left in the
background. It only copies. It never moves, renames or deletes anything of yours.

Folders it copies
  %TEMP%\claude                 every Claude Code session's scratch folder
  %TEMP%\skdl
  %USERPROFILE%\.claude         transcripts, memory, skills, uploads, settings
  %LOCALAPPDATA%\Claude\logs    Claude app logs
  Claude app (Store) LocalCache\Roaming and claude-cli-nodejs
  %APPDATA%\Claude              only if that folder exists
  any Cowork "scratch-workspaces" folder it finds under the Claude app's data
  (Browser cache folders inside the Claude app's own state are skipped: Cache,
   Code Cache, GPUCache and similar. They are not work and change constantly.)

Where things end up
  Documents\Claude Archive\
    Auto backup\Latest\             newest copy of every folder above. A file deleted from
                                    the original stays here.
    Auto backup\Earlier versions\   before a file in Latest is replaced, the older copy goes
                                    here, in a folder named for that run's date and time.
                                    Transcripts and logs that only grew are kept too, so every
                                    earlier version is kept.
    Auto backup\LAST RUN.txt        how the last run went, in plain words, map included
    Auto backup\_logs\backup-log.txt   one line per run
    Auto backup\_logs\runs\         the full list of files each run copied and checked
    Auto backup\_logs\copies.tsv    one line per copy: when, the original path, where the copy
                                    is, its SHA-256, where the version before it was kept, and
                                    whether it checked out. The map reads this.

    File life map\File life map.html   open this in Edge or Chrome. Click any file for its life
                                       story; the play button replays everything in time order.
    File life map\file-life-map.graphml  the same network for Gephi, Cytoscape or any graph tool
    File life map\file-life-map.json     the same data as plain JSON
    File life map\Earlier maps\<day>\    the last map of each earlier day. The maps are built
                                         from the backup, which keeps every version, so any older
                                         map can be rebuilt from it.
    File life map\_logs\                 build-log.txt (one line per build) and the last
                                         build's output and errors

    _backup tool\                   the installed tool, with Earlier versions of itself and
                                    Earlier settings (your Claude Code settings before install)

What the map knows about each file
  From the transcripts: who made it and when, every edit with the exact change, every version
  Claude Code saved before an edit, reads, runs, copies, moves and deletions done by Claude or
  by a command, and the request of yours that led to each step.
  From the backup: every copy made, checked byte for byte, and where each earlier version is.
  Files no transcript names but that the backup found in Claude's working folders (renders,
  exports, files a script made) are on the map too, from the first time the backup saw them.
  Transcripts Claude Code deletes after 30 days stay in the backup, and the map keeps reading
  them there, so old history doesn't drop off the map.
  What it can't know is said on each file, under "What the records don't show": for example,
  a file you changed by hand outside Claude between two backups.

How the map is built (open source, all on this laptop)
  scikit-learn      TF-IDF + truncated SVD text embeddings of each file's path, content and the
                    requests around it; k-nearest neighbours for "closest in content"
                    (sentence-transformers all-MiniLM-L6-v2 instead, if installed with
                    -WithNeuralModel)
  leidenalg/igraph  Leiden community detection: the coloured groups
  gensim            node2vec walks + Word2Vec: where a file sits in the network of sessions
  umap-learn        UMAP turns those embeddings into the 3D positions
  networkx          the graph itself and the GraphML export
  The viewer is 3d-force-graph and three.js, built into the one HTML file. It needs no
  internet and sends nothing anywhere.
  If a library didn't install, the map still builds with a plain fallback (Louvain groups,
  PCA layout) and its "How this map works" panel says which.

When the map rebuilds
  Every time a session starts or ends, and after a reply when the last build is more than
  10 minutes old (so it isn't rebuilt after every single reply). To rebuild it right now, run
  the backup by hand:
       powershell -ExecutionPolicy Bypass -File "%USERPROFILE%\Documents\Claude Archive\_backup tool\backup-claude-work.ps1"
  A build that runs over 20 minutes is stopped and the previous map stays.

Checks
  Every file is read, copied to a temporary .backup-partial file, and the copy's SHA-256 is
  compared with the bytes read from the original before it goes into Latest.
  Files still being written (a render in progress, open logs) are copied as they are and
  copied again after Claude's next reply.
  If Claude replies again while a run is still going, the run goes over everything once more
  when it finishes, so nothing from that reply is missed.
  If the drive would drop under 5 GB free, that folder is skipped for the run and a Windows
  notification tells you.

Install (on the laptop)
  Needs Python 3.10 or newer from python.org for the map (the backup works without it).
  1. Put this folder anywhere, for example Downloads\Claude backup job.
  2. Try the backup first, without copying anything:
       powershell -ExecutionPolicy Bypass -File backup-claude-work.ps1 -DryRun
     It prints each folder and how many files it would copy, and saves the full list.
  3. Install:
       powershell -ExecutionPolicy Bypass -File install-backup.ps1
     This copies the tool into Documents\Claude Archive\_backup tool, sets up the map's own
     Python environment there (roughly 500 MB of libraries, downloaded once), adds three hooks
     to your Claude Code settings (session start, after every reply, session end), saves a
     copy of your settings file first, and starts the first backup. The first one copies
     everything again, so it uses about as much space as last night's copy (around 6.5 GB,
     more if new work has piled up), then builds the first map. Sessions already open pick
     up the hooks after a restart.

Stop it
  powershell -ExecutionPolicy Bypass -File uninstall-backup.ps1
  This only takes the three hooks out of your Claude Code settings. Every backup and map stays.

Note
  Windows Storage Sense is on and set to clear temp files when the disk runs low.
  The backup copies new work after every reply, but turning Storage Sense's temp
  cleanup off (Settings > System > Storage > Storage Sense) closes the gap completely.

Growing map (version 1.2)
  After the first build the map keeps its shape and only places new files. To reshape it all, run
  map\filemap.py with --full. Remembered work is in File life map\_state.

Cut, graft, archive  (run from Documents\Claude Archive\_backup tool)
  python memory.py core
  python memory.py cut "moth" D:\moth.zip
  python memory.py graft D:\moth.zip
  python memory.py archive D:\Claude --days 30            (copies and verifies; frees nothing)
  python memory.py archive D:\Claude --days 30 --release  (then frees those earlier versions)

Version 1.4
  Double-click Documents\Claude Archive\"Open my memory map.cmd". The Branches button (top right)
  cuts, grafts, archives, updates, tidies and merges duplicates. The helper closes itself about
  90 seconds after you close the page. Duplicates are also merged when a session ends.
  Opening File life map.html directly still works, without the buttons.

Compression (version 1.6)
  When a session ends, superseded backup copies are gzip-compressed: older versions, and work you
  rejected and then replaced. Final versions and your own files are never compressed. Video, images
  and archives are left as they are. To get one back:
      python memory.py restore "path of the old copy"
  (.gz files also open with 7-Zip.) The map may still show the old name without .gz.
