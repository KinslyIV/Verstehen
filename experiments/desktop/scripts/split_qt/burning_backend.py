"""The split backend with the measurement route, run by path as the shell's child."""

from burn import with_burn_route

from verstehen.desktop.split import backend

backend.uvicorn_config = with_burn_route(backend.uvicorn_config)
raise SystemExit(backend.main())
