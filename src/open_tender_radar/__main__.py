import sys

from .cli import main

if sys.argv[1:2] == ["fetch-ted"]:
    from .fetch_ted import main as fetch_ted

    raise SystemExit(fetch_ted(sys.argv[2:]))
raise SystemExit(main())
