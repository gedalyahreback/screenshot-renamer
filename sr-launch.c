// Keep the app bundle's executable running for the entire AppKit session.
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/stat.h>
#include <string.h>
#include <Python.h>

int main(int argc, char **argv) {
    const char *home = getenv("HOME");
    if (!home || chdir(home) || chdir(".screenshot-renamer")) return 1;
    umask(077);
    if (!freopen("app.log", "a", stderr) || dup2(STDERR_FILENO, STDOUT_FILENO) < 0)
        return 1;
    char *python = NULL;
    if (asprintf(&python, "%s/.screenshot-renamer/.venv-" SR_VERSION "/bin/python3", home) < 0)
        return 1;
    unsetenv("__PYVENV_LAUNCHER__");
    unsetenv("PYTHONEXECUTABLE");
    char *args[] = {python, "-E", "-s", "menubar.py", NULL, NULL};
    for (int i = 1; i < argc; i++)
        if (!strcmp(argv[i], "--settings")) args[4] = argv[i];
    PyConfig config;
    PyConfig_InitPythonConfig(&config);
    config.use_environment = 0;
    config.user_site_directory = 0;
    PyStatus status = PyConfig_SetBytesString(&config, &config.executable, python);
    if (!PyStatus_Exception(status))
        status = PyConfig_SetBytesArgv(&config, args[4] ? 5 : 4, args);
    if (!PyStatus_Exception(status))
        status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    free(python);
    if (PyStatus_Exception(status)) Py_ExitStatusException(status);
    return Py_RunMain();
}
