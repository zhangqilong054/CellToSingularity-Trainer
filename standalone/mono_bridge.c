/*
 * mono_bridge.c - In-process Mono reflection bridge for the standalone trainer.
 *
 * Built with MinGW-w64: g++ -shared -Os -s -o mono_bridge.dll mono_bridge.c
 *
 * The DLL is injected into the game process. It attaches its worker thread to
 * the Mono root domain and serves simple line-based requests over a named pipe:
 *   \\.\pipe\CST_MonoBridge_<pid>
 *
 * This replaces Cheat Engine's MonoDataCollector without requiring CE.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#define PIPE_NAME_FMT "\\\\.\\pipe\\CST_MonoBridge_%lu"
#define LINE_MAX 32768

/* MonoType codes (mono/metadata/blob.h) */
#define MONO_TYPE_VOID       0x01
#define MONO_TYPE_BOOLEAN    0x02
#define MONO_TYPE_I4         0x08
#define MONO_TYPE_U4         0x09
#define MONO_TYPE_R8         0x0d
#define MONO_TYPE_STRING     0x0e
#define MONO_TYPE_VALUETYPE  0x11
#define MONO_TYPE_CLASS      0x12
#define MONO_TYPE_I8         0x0a
#define MONO_TYPE_U8         0x0b
#define MONO_TYPE_OBJECT     0x1c
#define MONO_TYPE_I          0x18
#define MONO_TYPE_U          0x19

static volatile LONG g_running = 1;
static void *g_domain = NULL;
static HMODULE g_mono = NULL;

/* Mono embedding API function pointers */
static void *(*p_get_root_domain)(void);
static void *(*p_thread_attach)(void *);
static void *(*p_domain_get_assemblies)(void *, unsigned int *);
static void (*p_domain_assembly_foreach)(void *, void (*)(void *, void *), void *);
static void (*p_assembly_foreach)(void (*)(void *, void *), void *);
static void *(*p_assembly_get_image)(void *);
static int   (*p_image_get_class_count)(void *);
static void *(*p_image_get_class)(void *, int);
static int   (*p_image_get_table_rows)(void *, int);
static void *(*p_class_get)(void *, unsigned int);
static const char *(*p_class_get_name)(void *);
static const char *(*p_class_get_namespace)(void *);
static void *(*p_class_get_parent)(void *);
static void *(*p_class_get_method_from_name)(void *, const char *, int);
static void *(*p_class_get_fields)(void *, void **);
static const char *(*p_field_get_name)(void *);
static int   (*p_field_get_offset)(void *);
static void *(*p_field_get_type)(void *);
static int   (*p_field_is_static)(void *);
static unsigned int (*p_field_get_flags)(void *);
static void *(*p_field_get_data)(void *);
static void *(*p_field_get_parent)(void *);
static void *(*p_type_get_class)(void *);
static int   (*p_type_get_type)(void *);
static void *(*p_method_get_return_type)(void *);
static void *(*p_method_signature)(void *);
static void *(*p_runtime_invoke)(void *, void *, void **, void **);
static void *(*p_object_unbox)(void *);
static void *(*p_string_new)(void *, const char *);
static void *(*p_object_to_string)(void *, void **);
static char *(*p_string_to_utf8)(void *);
static void  (*p_mono_free)(void *);

#define LOAD_SYM_OPT(name, ptr) \
  do { \
    *(void **)(&(ptr)) = (void *)GetProcAddress(g_mono, #name); \
  } while (0)

#define LOAD_SYM(name, ptr) \
  do { \
    *(void **)(&(ptr)) = (void *)GetProcAddress(g_mono, #name); \
    if (!(ptr)) { snprintf(err, errsz, "missing mono export: %s", #name); return 0; } \
  } while (0)

static int load_mono(char *err, size_t errsz)
{
  char path[MAX_PATH];
  DWORD n = GetModuleFileNameA(NULL, path, MAX_PATH);
  if (n == 0 || n >= MAX_PATH) goto try_handles;
  {
    char *slash = strrchr(path, '\\');
    if (slash) *slash = '\0';
    snprintf(path + strlen(path), sizeof(path) - strlen(path), "\\mono-2.0-bdwgc.dll");
    g_mono = GetModuleHandleA(path);
    if (!g_mono) g_mono = LoadLibraryA(path);
    if (g_mono) goto got_handle;
    slash = strrchr(path, '\\');
    if (slash) *slash = '\0';
    snprintf(path + strlen(path), sizeof(path) - strlen(path), "\\mono.dll");
    g_mono = GetModuleHandleA(path);
    if (!g_mono) g_mono = LoadLibraryA(path);
    if (g_mono) goto got_handle;
  }

try_handles:
  g_mono = GetModuleHandleA("mono-2.0-bdwgc.dll");
  if (!g_mono) g_mono = GetModuleHandleA("mono.dll");
  if (!g_mono) {
    snprintf(err, errsz, "cannot locate mono-2.0-bdwgc.dll / mono.dll");
    return 0;
  }

got_handle:
  LOAD_SYM(mono_get_root_domain, p_get_root_domain);
  LOAD_SYM(mono_thread_attach, p_thread_attach);
  LOAD_SYM(mono_assembly_get_image, p_assembly_get_image);
  LOAD_SYM(mono_class_get_name, p_class_get_name);
  LOAD_SYM(mono_class_get_namespace, p_class_get_namespace);
  LOAD_SYM(mono_class_get_parent, p_class_get_parent);
  LOAD_SYM(mono_class_get_method_from_name, p_class_get_method_from_name);
  LOAD_SYM(mono_class_get_fields, p_class_get_fields);
  LOAD_SYM(mono_field_get_name, p_field_get_name);
  LOAD_SYM(mono_field_get_offset, p_field_get_offset);
  LOAD_SYM(mono_field_get_type, p_field_get_type);
  LOAD_SYM(mono_field_get_data, p_field_get_data);
  LOAD_SYM(mono_field_get_parent, p_field_get_parent);
  LOAD_SYM(mono_type_get_class, p_type_get_class);
  LOAD_SYM(mono_type_get_type, p_type_get_type);
  LOAD_SYM(mono_runtime_invoke, p_runtime_invoke);
  LOAD_SYM(mono_object_unbox, p_object_unbox);
  LOAD_SYM(mono_string_new, p_string_new);
  LOAD_SYM(mono_object_to_string, p_object_to_string);
  LOAD_SYM(mono_string_to_utf8, p_string_to_utf8);
  LOAD_SYM(mono_free, p_mono_free);

  /* 新版 Mono（Unity 6）移除了部分旧导出，以下符号按可用性回退。 */
  LOAD_SYM_OPT(mono_domain_get_assemblies, p_domain_get_assemblies);
  LOAD_SYM_OPT(mono_domain_assembly_foreach, p_domain_assembly_foreach);
  LOAD_SYM_OPT(mono_assembly_foreach, p_assembly_foreach);
  LOAD_SYM_OPT(mono_image_get_class_count, p_image_get_class_count);
  LOAD_SYM_OPT(mono_image_get_class, p_image_get_class);
  LOAD_SYM_OPT(mono_image_get_table_rows, p_image_get_table_rows);
  LOAD_SYM_OPT(mono_class_get, p_class_get);
  LOAD_SYM_OPT(mono_field_is_static, p_field_is_static);
  LOAD_SYM_OPT(mono_field_get_flags, p_field_get_flags);
  LOAD_SYM_OPT(mono_method_get_return_type, p_method_get_return_type);
  LOAD_SYM_OPT(mono_method_signature, p_method_signature);

  if (!p_domain_get_assemblies && !p_domain_assembly_foreach && !p_assembly_foreach) {
    snprintf(err, errsz, "missing mono assembly enumeration export");
    return 0;
  }
  if (!(p_image_get_class_count && p_image_get_class) && !(p_image_get_table_rows && p_class_get)) {
    snprintf(err, errsz, "missing mono class enumeration export");
    return 0;
  }
  if (!p_field_is_static && !p_field_get_flags) {
    snprintf(err, errsz, "missing mono field flag export");
    return 0;
  }
  if (!p_method_get_return_type && !p_method_signature) {
    snprintf(err, errsz, "missing mono method signature export");
    return 0;
  }

  g_domain = p_get_root_domain();
  if (!g_domain) {
    snprintf(err, errsz, "mono_get_root_domain returned NULL");
    return 0;
  }
  p_thread_attach(g_domain);
  return 1;
}

static BOOL send_line(HANDLE pipe, const char *fmt, ...)
{
  char buf[LINE_MAX];
  va_list ap;
  int len;
  DWORD written;
  va_start(ap, fmt);
  len = vsnprintf(buf, sizeof(buf), fmt, ap);
  va_end(ap);
  if (len < 0) return FALSE;
  if (len >= (int)sizeof(buf) - 1) len = (int)sizeof(buf) - 2;
  buf[len++] = '\n';
  if (!WriteFile(pipe, buf, (DWORD)len, &written, NULL)) return FALSE;
  return written == (DWORD)len;
}

typedef struct {
  const char *name;
  void *found;
} find_ctx;

static void search_image_for_class(void *img, find_ctx *ctx)
{
  if (!img || ctx->found) return;
  if (p_image_get_class_count && p_image_get_class) {
    int ccount = p_image_get_class_count(img);
    int j;
    for (j = 0; j < ccount && !ctx->found; j++) {
      void *cls = p_image_get_class(img, j);
      const char *cn;
      if (!cls) continue;
      cn = p_class_get_name(cls);
      if (cn && strcmp(cn, ctx->name) == 0) ctx->found = cls;
    }
    return;
  }
  if (p_image_get_table_rows && p_class_get) {
    /* TypeDef 表（0x02）：遍历全部行，token = 0x02000000 | RID。 */
    int rows = p_image_get_table_rows(img, 0x02);
    int r;
    for (r = 1; r <= rows && !ctx->found; r++) {
      void *cls = p_class_get(img, 0x02000000u | (unsigned int)r);
      const char *cn;
      if (!cls) continue;
      cn = p_class_get_name(cls);
      if (cn && strcmp(cn, ctx->name) == 0) ctx->found = cls;
    }
  }
}

static void on_assembly(void *asm_ptr, void *user)
{
  find_ctx *ctx = (find_ctx *)user;
  void *img;
  if (!ctx || ctx->found || !asm_ptr) return;
  img = p_assembly_get_image(asm_ptr);
  if (img) search_image_for_class(img, ctx);
}

static void *find_class_by_name(const char *name)
{
  find_ctx ctx;
  if (!g_domain) return NULL;
  ctx.name = name;
  ctx.found = NULL;
  if (p_domain_assembly_foreach) {
    p_domain_assembly_foreach(g_domain, on_assembly, &ctx);
  } else if (p_assembly_foreach) {
    p_assembly_foreach(on_assembly, &ctx);
  } else if (p_domain_get_assemblies) {
    unsigned int acount = 0, i;
    void **asms = (void **)p_domain_get_assemblies(g_domain, &acount);
    if (asms) {
      for (i = 0; i < acount && !ctx.found; i++) {
        void *img = p_assembly_get_image(asms[i]);
        if (img) search_image_for_class(img, &ctx);
      }
    }
  }
  return ctx.found;
}

static void *find_method_in_chain(void *cls, const char *name, int pcount)
{
  void *cur = cls;
  int guard = 0;
  while (cur && guard++ < 64) {
    void *m = p_class_get_method_from_name(cur, name, pcount);
    if (m) return m;
    cur = p_class_get_parent(cur);
  }
  return NULL;
}

static int field_is_static(void *f)
{
  if (p_field_is_static) return p_field_is_static(f) != 0;
  if (p_field_get_flags) return (p_field_get_flags(f) & 0x0010u) != 0; /* FIELD_ATTRIBUTE_STATIC */
  return 0;
}

static int method_return_type_code(void *m)
{
  void *rt = NULL;
  if (p_method_get_return_type) {
    rt = p_method_get_return_type(m);
  } else if (p_method_signature) {
    void *sig = p_method_signature(m);
    if (sig) rt = *(void **)sig; /* MonoMethodSignature.ret 位于偏移 0 */
  }
  return rt ? p_type_get_type(rt) : 0;
}

static void emit_fields(HANDLE pipe, void *cls, int want_static, int inherited)
{
  void *cur = cls;
  int guard = 0;
  while (cur && guard++ < 32) {
    void *iter = NULL;
    void *f;
    while ((f = p_class_get_fields(cur, &iter)) != NULL) {
      int is_static = field_is_static(f);
      void *type;
      int tcode;
      void *tcls;
      const char *fname;
      if (is_static != want_static) continue;
      if (!inherited && p_field_get_parent(f) != cur) continue;
      fname = p_field_get_name(f);
      type = p_field_get_type(f);
      tcode = type ? p_type_get_type(type) : 0;
      tcls = (tcode == MONO_TYPE_VALUETYPE || tcode == MONO_TYPE_CLASS)
             ? p_type_get_class(type) : NULL;
      send_line(pipe, "FIELD %s %llx %llx %d %llx",
                fname ? fname : "?",
                (unsigned long long)(uintptr_t)p_field_get_offset(f),
                (unsigned long long)(uintptr_t)(is_static ? p_field_get_data(f) : NULL),
                tcode,
                (unsigned long long)(uintptr_t)tcls);
    }
    if (!inherited) break;
    cur = p_class_get_parent(cur);
  }
  send_line(pipe, "END");
}

static char *next_token(char **cursor)
{
  char *s = *cursor;
  char *start;
  while (*s == ' ' || *s == '\t') s++;
  if (!*s) { *cursor = s; return NULL; }
  start = s;
  while (*s && *s != ' ' && *s != '\t') s++;
  if (*s) { *s = '\0'; s++; }
  *cursor = s;
  return start;
}

static void handle_invoke(HANDLE pipe, char *line)
{
  /* INVOKE <method_hex> <obj_hex> <argc> [D:<val>|B:<0|1>|I:<val>|S:<utf8>|P:<hex>]... */
  char *tok, *cursor = line;
  void *method, *obj;
  long argc, i;
  void **args = NULL;
  void **arg_objs = NULL;
  void *exc = NULL;
  void *ret = NULL;
  int rtype;
  char *msg = NULL;

  if (!p_runtime_invoke) { send_line(pipe, "ERR mono not initialized"); return; }
  tok = next_token(&cursor); /* method */
  if (!tok) { send_line(pipe, "ERR bad INVOKE"); return; }
  method = (void *)(uintptr_t)strtoull(tok, NULL, 16);
  tok = next_token(&cursor);
  if (!tok) { send_line(pipe, "ERR bad INVOKE obj"); return; }
  obj = (void *)(uintptr_t)strtoull(tok, NULL, 16);
  tok = next_token(&cursor);
  if (!tok) { send_line(pipe, "ERR bad INVOKE argc"); return; }
  argc = strtol(tok, NULL, 10);
  if (argc < 0 || argc > 16) { send_line(pipe, "ERR invalid argc"); return; }

  if (argc > 0) {
    args = (void **)calloc((size_t)argc, sizeof(void *));
    arg_objs = (void **)calloc((size_t)argc, sizeof(void *));
    if (!args || !arg_objs) {
      free(args); free(arg_objs);
      send_line(pipe, "ERR out of memory");
      return;
    }
  }
  for (i = 0; i < argc; i++) {
    char *arg = next_token(&cursor);
    if (!arg || strlen(arg) < 2) {
      free(args); free(arg_objs);
      send_line(pipe, "ERR missing argument");
      return;
    }
    if (arg[1] != ':') {
      free(args); free(arg_objs);
      send_line(pipe, "ERR argument tag required");
      return;
    }
    switch (arg[0]) {
      case 'D': {
        double *v = (double *)malloc(sizeof(double));
        *v = strtod(arg + 2, NULL);
        arg_objs[i] = v;
        args[i] = v;
        break;
      }
      case 'B': {
        unsigned char *v = (unsigned char *)malloc(sizeof(unsigned char));
        *v = (strcmp(arg + 2, "1") == 0 || strcasecmp(arg + 2, "true") == 0) ? 1 : 0;
        arg_objs[i] = v;
        args[i] = v;
        break;
      }
      case 'I': {
        int *v = (int *)malloc(sizeof(int));
        *v = (int)strtol(arg + 2, NULL, 10);
        arg_objs[i] = v;
        args[i] = v;
        break;
      }
      case 'P': {
        /* 引用类型参数：params[i] 直接放对象指针（不是指针的地址）。 */
        args[i] = (void *)(uintptr_t)strtoull(arg + 2, NULL, 16);
        break;
      }
      case 'S': {
        /* 引用类型参数：同上，直接传 MonoString*。 */
        args[i] = p_string_new(g_domain, arg + 2);
        break;
      }
      default:
        free(args); free(arg_objs);
        send_line(pipe, "ERR unknown argument type");
        return;
    }
  }

  ret = p_runtime_invoke(method, obj, args, &exc);
  if (exc) {
    if (p_object_to_string && p_string_to_utf8) {
      void *so = p_object_to_string(exc, NULL);
      if (so) msg = p_string_to_utf8(so);
    }
    send_line(pipe, "ERR mono exception%s%s", msg ? ": " : "", msg ? msg : "");
    if (msg && p_mono_free) p_mono_free(msg);
    goto cleanup;
  }

  rtype = method_return_type_code(method);
  switch (rtype) {
    case MONO_TYPE_VOID:
      send_line(pipe, "RET V 0");
      break;
    case MONO_TYPE_BOOLEAN:
      send_line(pipe, "RET B %d", ret && *(unsigned char *)p_object_unbox(ret) ? 1 : 0);
      break;
    case MONO_TYPE_R8:
      send_line(pipe, "RET D %.17g", ret ? *(double *)p_object_unbox(ret) : 0.0);
      break;
    case MONO_TYPE_I4:
    case MONO_TYPE_U4:
      send_line(pipe, "RET I %d", ret ? *(int *)p_object_unbox(ret) : 0);
      break;
    default:
      send_line(pipe, "RET P %llx", (unsigned long long)(uintptr_t)ret);
      break;
  }

cleanup:
  for (i = 0; i < argc; i++) {
    if (arg_objs[i]) free(arg_objs[i]);
  }
  free(args);
  free(arg_objs);
}

static void handle_read(HANDLE pipe, const char *line)
{
  unsigned long long addr;
  long size;
  unsigned char *buf;
  long i;
  if (sscanf(line, "READ %llx %ld", &addr, &size) != 2 || size <= 0 || size > 4096) {
    send_line(pipe, "ERR bad READ");
    return;
  }
  buf = (unsigned char *)(uintptr_t)addr;
  {
    char out[4096 * 2 + 16];
    int pos = 0;
    for (i = 0; i < size; i++) {
      pos += snprintf(out + pos, sizeof(out) - (size_t)pos, "%02x", buf[i]);
    }
    send_line(pipe, "HEX %s", out);
  }
}

static void handle_write(HANDLE pipe, const char *line)
{
  unsigned long long addr;
  char type;
  char value[128];
  if (sscanf(line, "WRITE %llx %c %127s", &addr, &type, value) != 3) {
    send_line(pipe, "ERR bad WRITE");
    return;
  }
  switch (type) {
    case 'D': *(double *)(uintptr_t)addr = strtod(value, NULL); break;
    case 'I': *(int64_t *)(uintptr_t)addr = strtoll(value, NULL, 10); break;
    case 'B': *(unsigned char *)(uintptr_t)addr = (unsigned char)strtol(value, NULL, 10); break;
    default: send_line(pipe, "ERR bad WRITE type"); return;
  }
  send_line(pipe, "OK");
}

static DWORD WINAPI pipe_thread(LPVOID param)
{
  char pipename[128];
  char line[LINE_MAX];
  (void)param;
  snprintf(pipename, sizeof(pipename), PIPE_NAME_FMT, GetCurrentProcessId());

  while (g_running) {
    HANDLE pipe = CreateNamedPipeA(
      pipename, PIPE_ACCESS_DUPLEX,
      PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_WAIT,
      1, LINE_MAX, LINE_MAX, 0, NULL);
    if (pipe == INVALID_HANDLE_VALUE) { Sleep(100); continue; }
    if (!ConnectNamedPipe(pipe, NULL) && GetLastError() != ERROR_PIPE_CONNECTED) {
      CloseHandle(pipe);
      continue;
    }
    while (g_running) {
      DWORD got = 0;
      char *nl;
      if (!ReadFile(pipe, line, sizeof(line) - 1, &got, NULL) || got == 0) break;
      line[got] = '\0';
      nl = strchr(line, '\n');
      if (nl) *nl = '\0';
      {
        char *cr = strchr(line, '\r');
        if (cr) *cr = '\0';
      }
      if (strncmp(line, "PING", 4) == 0) {
        send_line(pipe, "OK");
      } else if (strncmp(line, "INIT", 4) == 0) {
        char err[256];
        if (!g_domain && !load_mono(err, sizeof(err))) {
          send_line(pipe, "ERR %s", err);
        } else {
          send_line(pipe, "OK %llx", (unsigned long long)(uintptr_t)g_domain);
        }
      } else if (strncmp(line, "FINDCLASS ", 10) == 0) {
        void *cls = find_class_by_name(line + 10);
        send_line(pipe, cls ? "PTR %llx" : "ERR class not found",
                  (unsigned long long)(uintptr_t)cls);
      } else if (strncmp(line, "CLASSPARENT ", 12) == 0) {
        void *cls = (void *)(uintptr_t)strtoull(line + 12, NULL, 16);
        void *parent = cls ? p_class_get_parent(cls) : NULL;
        send_line(pipe, "PTR %llx", (unsigned long long)(uintptr_t)parent);
      } else if (strncmp(line, "FINDMETHOD ", 11) == 0) {
        char *cur = line + 11;
        char *cstr = next_token(&cur);
        char *mname = next_token(&cur);
        char *pcstr = next_token(&cur);
        void *m = NULL;
        if (cstr && mname && pcstr) {
          void *cls = (void *)(uintptr_t)strtoull(cstr, NULL, 16);
          m = find_method_in_chain(cls, mname, (int)strtol(pcstr, NULL, 10));
        }
        send_line(pipe, m ? "PTR %llx" : "ERR method not found",
                  (unsigned long long)(uintptr_t)m);
      } else if (strncmp(line, "ENUMFIELDS ", 11) == 0) {
        char *cur = line + 11;
        char *cstr = next_token(&cur);
        char *sstr = next_token(&cur);
        char *istr = next_token(&cur);
        if (cstr && sstr && istr) {
          emit_fields(pipe, (void *)(uintptr_t)strtoull(cstr, NULL, 16),
                      atoi(sstr), atoi(istr));
        } else {
          send_line(pipe, "ERR bad ENUMFIELDS");
        }
      } else if (strncmp(line, "INVOKE ", 7) == 0) {
        handle_invoke(pipe, line + 7);
      } else if (strncmp(line, "READ ", 5) == 0) {
        handle_read(pipe, line);
      } else if (strncmp(line, "WRITE ", 6) == 0) {
        handle_write(pipe, line);
      } else if (strncmp(line, "QUIT", 4) == 0) {
        send_line(pipe, "OK");
        break;
      } else {
        send_line(pipe, "ERR unknown command");
      }
    }
    DisconnectNamedPipe(pipe);
    CloseHandle(pipe);
  }
  return 0;
}

BOOL APIENTRY DllMain(HMODULE hModule, DWORD reason, LPVOID reserved)
{
  (void)reserved;
  if (reason == DLL_PROCESS_ATTACH) {
    HANDLE th;
    DisableThreadLibraryCalls(hModule);
    th = CreateThread(NULL, 0, pipe_thread, NULL, 0, NULL);
    if (th) CloseHandle(th);
  } else if (reason == DLL_PROCESS_DETACH) {
    InterlockedExchange(&g_running, 0);
  }
  return TRUE;
}
