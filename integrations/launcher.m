#import <Foundation/Foundation.h>
#include <Python.h>

// launcher.log keeps at most this much from earlier runs, plus as much again in launcher.log.1.
static const unsigned long long MAX_LOG_SIZE = 1024 * 1024;

// Native executable for "Coding Agent Status Bar.app". install.sh compiles it with
// PYTHON_EXECUTABLE set to the Python in ~/.local/share/coding-agent-status-bar and, if you use
// XDG_CONFIG_HOME, STATUS_BAR_CONFIG_HOME set to it.
int main(int argc, char **argv) {
    @autoreleasepool {
        // Keep the native executable inside the bundle while Python runs in-process.
        // exec-ing a bare interpreter loses the app identity needed by status items.
        BOOL check = argc > 1 && strcmp(argv[1], "--check") == 0;
        if (!check) {
            NSString *dir = [NSHomeDirectory() stringByAppendingPathComponent:
                @"Library/Logs/CodingAgentStatusBar"];
            [NSFileManager.defaultManager createDirectoryAtPath:dir
                withIntermediateDirectories:YES attributes:nil error:nil];
            NSString *log = [dir stringByAppendingPathComponent:@"launcher.log"];
            NSDictionary *attributes = [NSFileManager.defaultManager attributesOfItemAtPath:log error:nil];
            if (attributes.fileSize > MAX_LOG_SIZE)
                rename(log.fileSystemRepresentation,
                    [log stringByAppendingString:@".1"].fileSystemRepresentation);
            freopen(log.fileSystemRepresentation, "a", stderr);
        }

#ifdef STATUS_BAR_CONFIG_HOME
        // An app opened from the Dock or Finder doesn't get your shell's variables, so use the
        // folder the plugin and hooks were installed with.
        setenv("XDG_CONFIG_HOME", STATUS_BAR_CONFIG_HOME, 1);
#endif

        PyConfig config;
        PyConfig_InitPythonConfig(&config);
        config.use_environment = 0;
        config.parse_argv = 0;
        PyStatus status = PyConfig_SetBytesString(&config, &config.program_name, PYTHON_EXECUTABLE);
        if (!PyStatus_Exception(status))
            status = PyConfig_SetBytesString(&config, &config.executable, PYTHON_EXECUTABLE);
        if (!PyStatus_Exception(status))
            status = Py_InitializeFromConfig(&config);
        PyConfig_Clear(&config);
        if (PyStatus_Exception(status))
            Py_ExitStatusException(status);

        int result;
        if (check) {
            NSString *identifier = NSBundle.mainBundle.bundleIdentifier ?: @"(not in an app bundle)";
            printf("App identity: %s\n", identifier.UTF8String);
            fflush(stdout);
            result = PyRun_SimpleString("from coding_agent_status_bar.app import main\nprint('Python imports: OK', flush=True)");
            Py_FinalizeEx();
        } else {
            result = PyRun_SimpleString("from coding_agent_status_bar.app import main\nmain()");
        }
        return result == 0 ? 0 : 1;
    }
}
