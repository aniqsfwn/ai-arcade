"""Start one bundled service: run_service.py <its packages folder> <its own folder>.

The bundle carries one packages folder per service, so the three frameworks never share versions. The folder is
added the way Python adds its own site-packages, so packages that register themselves through .pth files still load.
"""
import runpy
import site
import sys

packages, folder = sys.argv[1], sys.argv[2]
site.addsitedir(packages)
sys.path.insert(0, folder)
sys.argv = ["app"]
runpy.run_module("app", run_name="__main__", alter_sys=True)
