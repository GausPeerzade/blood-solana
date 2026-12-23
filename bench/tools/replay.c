/* Stands in for the compilers while the tool itself is measured: it hands back what the real ones gave
 * in a recorded run. measure.py builds it and links it under their names.
 *
 *   blood build ... -o DIR ENTRY   copies the recorded IR of ENTRY to DIR
 *   clang ... -o FILE              copies the recorded FILE; the same for ld.lld
 *   anything --version             prints what the real one printed
 *
 * $REPLAY holds the recordings: `blood.version`, `clang.version`, and a folder for each program with the
 * files of its build. The folder is named by the start of the output's folder, up to `.`. */
#include <dirent.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <unistd.h>

static void copy(const char *from, const char *to) {
  static char buffer[1 << 20];
  int in = open(from, O_RDONLY), out = open(to, O_WRONLY | O_CREAT | O_TRUNC, 0644);
  if (in < 0 || out < 0) { fprintf(stderr, "replay: cannot copy %s to %s\n", from, to); exit(1); }
  for (ssize_t n; (n = read(in, buffer, sizeof buffer)) > 0;)
    if (write(out, buffer, n) != n) exit(1);
  close(in);
  close(out);
}

int main(int argc, char **argv) {
  const char *top = getenv("REPLAY"), *name = strrchr(argv[0], '/'), *out = 0;
  char from[4096], to[4096], program[256] = "";
  name = name ? name + 1 : argv[0];
  if (!top) return 1;
  if (argc == 2 && !strcmp(argv[1], "--version")) {
    snprintf(from, sizeof from, "%s/%s.version", top, name);
    copy(from, "/dev/stdout");
    return 0;
  }
  if (!strcmp(name, "blood") && !strcmp(argv[1], "test")) return 0;
  for (int i = 1; i + 1 < argc; i++) if (!strcmp(argv[i], "-o")) out = argv[i + 1];
  if (!out) return 1;
  if (!strcmp(name, "blood")) {
    sscanf(argv[argc - 1], "%255[^.]", program);
    snprintf(from, sizeof from, "%s/%s/blood-ir", top, program);
    mkdir(out, 0755);
    DIR *d = opendir(from);
    if (!d) return 1;
    for (struct dirent *e; (e = readdir(d));) {
      if (e->d_name[0] == '.') continue;
      char file[8192];
      snprintf(file, sizeof file, "%s/%s", from, e->d_name);
      snprintf(to, sizeof to, "%s/%.1000s", out, e->d_name);
      copy(file, to);
    }
    return 0;
  }
  /* out is .../PROGRAM.work.PID.N/FILE, or PROGRAM.main.work... */
  const char *file = strrchr(out, '/'), *folder = file;
  if (!file) return 1;
  while (folder > out && folder[-1] != '/') folder--;
  sscanf(folder, "%255[^.]", program);
  snprintf(from, sizeof from, "%s/%s%s", top, program, file);
  copy(from, out);
  return 0;
}
