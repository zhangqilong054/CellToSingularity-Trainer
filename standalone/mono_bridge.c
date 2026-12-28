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
static void *(*p_class_vtable)(void *, void *);
static void *(*p_vtable_static_data)(void *);
static void *(*p_unity_vtable_static_data)(void *);
static void *(*p_class_get_type)(void *);
static void *(*p_type_get_object)(void *, void *);
static void *(*p_type_get_class)(void *);
static int   (*p_type_get_type)(void *);
static void *(*p_method_get_return_type)(void *);
static void *(*p_method_signature)(void *);
static void *(*p_runtime_invoke)(void *, void *, void **, void **);
static void *(*p_object_unbox)(void *);
static void *(*p_object_get_class)(void *);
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
  LOAD_SYM(mono_object_get_class, p_object_get_class);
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
  LOAD_SYM_OPT(mono_class_vtable, p_class_vtable);
  LOAD_SYM_OPT(mono_vtable_get_static_field_data, p_vtable_static_data);
  LOAD_SYM_OPT(mono_unity_vtable_get_static_field_data, p_unity_vtable_static_data);
  LOAD_SYM_OPT(mono_class_get_type, p_class_get_type);
  LOAD_SYM_OPT(mono_type_get_object, p_type_get_object);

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

/* Unity 的 Mono 分支里 mono_field_get_data() 对部分 vtable 静态引用字段
 * 会返回 NULL。改用 class_vtable -> static_field_data + field_offset 计算，
 * 并保留 field_get_data 作为回退。 */
static void *static_field_address(void *f)
{
  void *addr = NULL;
  void *fparent = p_field_get_parent ? p_field_get_parent(f) : NULL;
  unsigned int off = (unsigned int)(uintptr_t)p_field_get_offset(f);
  if (fparent && p_class_vtable && (p_vtable_static_data || p_unity_vtable_static_data)) {
    void *vt = p_class_vtable(g_domain, fparent);
    if (vt) {
      void *base = NULL;
      if (p_vtable_static_data) base = p_vtable_static_data(vt);
      if (!base && p_unity_vtable_static_data) base = p_unity_vtable_static_data(vt);
      if (base) addr = (char *)base + off;
    }
  }
  if (!addr && p_field_get_data) addr = p_field_get_data(f);
  return addr;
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
                (unsigned long long)(uintptr_t)(is_static ? static_field_address(f) : NULL),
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

/* Parse "<method_hex> <obj_hex> <argc> [tag:value]..." shared by INVOKE / MINVOKE. */
static int parse_invoke_head(char *cursor, void **method_out, void **obj_out,
                             long *argc_out, void ***args_out, void ***arg_objs_out)
{
  char *tok = next_token(&cursor);
  void *method, *obj;
  long argc, i;
  void **args = NULL, **arg_objs = NULL;

  if (!tok) return 0;
  method = (void *)(uintptr_t)strtoull(tok, NULL, 16);
  tok = next_token(&cursor);
  if (!tok) return 0;
  obj = (void *)(uintptr_t)strtoull(tok, NULL, 16);
  tok = next_token(&cursor);
  if (!tok) return 0;
  argc = strtol(tok, NULL, 10);
  if (argc < 0 || argc > 16) return 0;

  if (argc > 0) {
    args = (void **)calloc((size_t)argc, sizeof(void *));
    arg_objs = (void **)calloc((size_t)argc, sizeof(void *));
    if (!args || !arg_objs) {
      free(args); free(arg_objs);
      return 0;
    }
  }
  for (i = 0; i < argc; i++) {
    char *arg = next_token(&cursor);
    if (!arg || strlen(arg) < 2 || arg[1] != ':') goto fail;
    switch (arg[0]) {
      case 'D': {
        double *v = (double *)malloc(sizeof(double));
        if (!v) goto fail;
        *v = strtod(arg + 2, NULL);
        arg_objs[i] = v;
        args[i] = v;
        break;
      }
      case 'B': {
        unsigned char *v = (unsigned char *)malloc(sizeof(unsigned char));
        if (!v) goto fail;
        *v = (strcmp(arg + 2, "1") == 0 || strcasecmp(arg + 2, "true") == 0) ? 1 : 0;
        arg_objs[i] = v;
        args[i] = v;
        break;
      }
      case 'I': {
        int *v = (int *)malloc(sizeof(int));
        if (!v) goto fail;
        *v = (int)strtol(arg + 2, NULL, 10);
        arg_objs[i] = v;
        args[i] = v;
        break;
      }
      case 'P':
        /* 引用类型参数：params[i] 直接放对象指针（不是指针的地址）。 */
        args[i] = (void *)(uintptr_t)strtoull(arg + 2, NULL, 16);
        break;
      case 'S':
        /* 引用类型参数：同上，直接传 MonoString*。 */
        args[i] = p_string_new(g_domain, arg + 2);
        break;
      default:
        goto fail;
    }
  }
  *method_out = method;
  *obj_out = obj;
  *argc_out = argc;
  *args_out = args;
  *arg_objs_out = arg_objs;
  return 1;

fail:
  for (i = 0; i < argc; i++) {
    if (arg_objs && arg_objs[i]) free(arg_objs[i]);
  }
  free(args);
  free(arg_objs);
  return 0;
}

static void format_invoke_result(void *method, void *ret, void *exc,
                                 char *out, size_t outsz)
{
  if (exc) {
    char *msg = NULL;
    if (p_object_to_string && p_string_to_utf8) {
      void *so = p_object_to_string(exc, NULL);
      if (so) msg = p_string_to_utf8(so);
    }
    /* Protocol is one line per response: .NET exception strings contain
     * newlines in their stack trace, which would split one ERR into many
     * lines and desynchronize every subsequent pipe request/response. */
    if (msg) {
      char *p;
      for (p = msg; *p; ++p) {
        if (*p == '\r' || *p == '\n') *p = ' ';
      }
    }
    snprintf(out, outsz, "ERR mono exception%s%s", msg ? ": " : "", msg ? msg : "");
    if (msg && p_mono_free) p_mono_free(msg);
    return;
  }
  switch (method_return_type_code(method)) {
    case MONO_TYPE_VOID:
      snprintf(out, outsz, "RET V 0");
      break;
    case MONO_TYPE_BOOLEAN:
      snprintf(out, outsz, "RET B %d", ret && *(unsigned char *)p_object_unbox(ret) ? 1 : 0);
      break;
    case MONO_TYPE_R8:
      snprintf(out, outsz, "RET D %.17g", ret ? *(double *)p_object_unbox(ret) : 0.0);
      break;
    case MONO_TYPE_I4:
    case MONO_TYPE_U4:
      snprintf(out, outsz, "RET I %d", ret ? *(int *)p_object_unbox(ret) : 0);
      break;
    default:
      snprintf(out, outsz, "RET P %llx", (unsigned long long)(uintptr_t)ret);
      break;
  }
}

static void handle_invoke(HANDLE pipe, char *line)
{
  /* INVOKE <method_hex> <obj_hex> <argc> [D:<val>|B:<0|1>|I:<val>|S:<utf8>|P:<hex>]... */
  void *method = NULL, *obj = NULL, *exc = NULL, *ret = NULL;
  long argc = 0, i;
  void **args = NULL, **arg_objs = NULL;
  char result[512];

  if (!p_runtime_invoke) { send_line(pipe, "ERR mono not initialized"); return; }
  if (!parse_invoke_head(line, &method, &obj, &argc, &args, &arg_objs)) {
    send_line(pipe, "ERR bad INVOKE");
    return;
  }
  ret = p_runtime_invoke(method, obj, args, &exc);
  format_invoke_result(method, ret, exc, result, sizeof(result));
  send_line(pipe, "%s", result);
  for (i = 0; i < argc; i++) {
    if (arg_objs[i]) free(arg_objs[i]);
  }
  free(args);
  free(arg_objs);
}

/* ---------- Unity main-thread dispatch ----------
 * Some game APIs (DashboardUI.RefreshStore / Calculator.OnItemBought) build
 * UnityEngine.UI/Mesh objects and MUST run on Unity's main thread. Calling
 * them from the pipe worker thread crashes the game (UnityEngine.Mesh::Internal_Create).
 * Instead, INVOKE-on-main-thread queues a task and wakes Unity's message pump;
 * a WH_GETMESSAGE hook (executed in the thread calling GetMessage/PeekMessage)
 * drains the queue on the main thread.
 */
#define WM_BRIDGE_TASK (WM_APP + 0x7431)
#define MT_WAIT_MS 5000

typedef struct mt_task {
  void *method;
  void *obj;
  int argc;
  void **args;
  void **arg_objs;
  HANDLE done;
  volatile LONG state;      /* 0=queued, 1=running, 2=completed */
  volatile LONG abandoned;  /* waiter gave up; main thread frees the task */
  char result[512];
  struct mt_task *next;
} mt_task;

static HMODULE g_module = NULL;
static HHOOK g_msg_hook = NULL;
static DWORD g_main_tid = 0;
static CRITICAL_SECTION g_mt_cs;
static int g_mt_cs_ready = 0;
static mt_task *g_mt_head = NULL, *g_mt_tail = NULL;

typedef struct {
  DWORD pid;
  HWND best;
  int best_score;
} win_ctx;

static BOOL CALLBACK enum_windows_cb(HWND hwnd, LPARAM lparam)
{
  win_ctx *ctx = (win_ctx *)lparam;
  DWORD pid = 0;
  char cls[128];
  int score = 0;
  if (!IsWindow(hwnd)) return TRUE;
  GetWindowThreadProcessId(hwnd, &pid);
  if (pid != ctx->pid) return TRUE;
  if (!GetClassNameA(hwnd, cls, sizeof(cls))) return TRUE;
  if (strncmp(cls, "Unity", 5) == 0) score += 100;
  if (IsWindowVisible(hwnd)) score += 50;
  if (score > ctx->best_score) {
    ctx->best_score = score;
    ctx->best = hwnd;
  }
  return TRUE;
}

static DWORD find_unity_thread_id(void)
{
  win_ctx ctx;
  ctx.pid = GetCurrentProcessId();
  ctx.best = NULL;
  ctx.best_score = 0;
  EnumWindows(enum_windows_cb, (LPARAM)&ctx);
  return ctx.best ? GetWindowThreadProcessId(ctx.best, NULL) : 0;
}

static int unlink_task_locked(mt_task *t)
{
  mt_task *cur = g_mt_head, *prev = NULL;
  while (cur) {
    if (cur == t) {
      if (prev) prev->next = t->next;
      else g_mt_head = t->next;
      if (g_mt_tail == t) g_mt_tail = prev;
      t->next = NULL;
      return 1;
    }
    prev = cur;
    cur = cur->next;
  }
  return 0;
}

static void free_mt_task(mt_task *t)
{
  long i;
  if (!t) return;
  if (t->done) CloseHandle(t->done);
  for (i = 0; i < t->argc; i++) {
    if (t->arg_objs[i]) free(t->arg_objs[i]);
  }
  free(t->args);
  free(t->arg_objs);
  free(t);
}

static void drain_main_thread_tasks(void)
{
  mt_task *list, *t;
  if (!g_mt_cs_ready) return;
  EnterCriticalSection(&g_mt_cs);
  list = g_mt_head;
  g_mt_head = g_mt_tail = NULL;
  LeaveCriticalSection(&g_mt_cs);
  if (!list) return;
  if (g_domain && p_thread_attach) p_thread_attach(g_domain);
  for (t = list; t; ) {
    mt_task *next = t->next;
    void *exc = NULL;
    void *ret = NULL;
    int abandoned;
    InterlockedExchange(&t->state, 1);
    if (p_runtime_invoke && t->method) {
      ret = p_runtime_invoke(t->method, t->obj, t->args, &exc);
      format_invoke_result(t->method, ret, exc, t->result, sizeof(t->result));
    } else {
      snprintf(t->result, sizeof(t->result), "ERR mono not initialized");
    }
    EnterCriticalSection(&g_mt_cs);
    InterlockedExchange(&t->state, 2);
    abandoned = (int)InterlockedCompareExchange(&t->abandoned, 0, 0);
    LeaveCriticalSection(&g_mt_cs);
    if (!abandoned) SetEvent(t->done);
    else free_mt_task(t);
    t = next;
  }
}

static LRESULT CALLBACK get_message_hook(int nCode, WPARAM wParam, LPARAM lParam)
{
  if (nCode >= 0) {
    MSG *m = (MSG *)lParam;
    if (m && m->message == WM_BRIDGE_TASK) {
      drain_main_thread_tasks();
      m->message = WM_NULL;
    }
  }
  return CallNextHookEx(g_msg_hook, nCode, wParam, lParam);
}

static int ensure_main_hook(void)
{
  DWORD tid;
  if (g_msg_hook) return 1;
  if (!g_module) return 0;
  tid = find_unity_thread_id();
  if (!tid || tid == GetCurrentThreadId()) return 0;
  g_main_tid = tid;
  g_msg_hook = SetWindowsHookExA(WH_GETMESSAGE, get_message_hook, g_module, tid);
  if (!g_msg_hook) {
    g_main_tid = 0;
    return 0;
  }
  return 1;
}

static void handle_minvoke(HANDLE pipe, char *line)
{
  /* MINVOKE <method_hex> <obj_hex> <argc> [tag:value]...
   * Same protocol as INVOKE, but executed on Unity's main thread. */
  void *method = NULL, *obj = NULL;
  long argc = 0, i;
  void **args = NULL, **arg_objs = NULL;
  mt_task *t;
  DWORD wait;
  char result[512];

  if (!p_runtime_invoke) { send_line(pipe, "ERR mono not initialized"); return; }
  if (!ensure_main_hook()) { send_line(pipe, "ERR main thread hook unavailable"); return; }
  if (!parse_invoke_head(line, &method, &obj, &argc, &args, &arg_objs)) {
    send_line(pipe, "ERR bad MINVOKE");
    return;
  }
  t = (mt_task *)calloc(1, sizeof(mt_task));
  if (!t) {
    for (i = 0; i < argc; i++) if (arg_objs[i]) free(arg_objs[i]);
    free(args); free(arg_objs);
    send_line(pipe, "ERR out of memory");
    return;
  }
  t->done = CreateEventA(NULL, TRUE, FALSE, NULL);
  if (!t->done) {
    free_mt_task(t);
    for (i = 0; i < argc; i++) if (arg_objs[i]) free(arg_objs[i]);
    free(args); free(arg_objs);
    send_line(pipe, "ERR out of memory");
    return;
  }
  t->method = method;
  t->obj = obj;
  t->argc = (int)argc;
  t->args = args;
  t->arg_objs = arg_objs;
  EnterCriticalSection(&g_mt_cs);
  if (g_mt_tail) g_mt_tail->next = t;
  else g_mt_head = t;
  g_mt_tail = t;
  LeaveCriticalSection(&g_mt_cs);

  if (!PostThreadMessageA(g_main_tid, WM_BRIDGE_TASK, 0, 0)) {
    DWORD err = GetLastError();
    int removed;
    EnterCriticalSection(&g_mt_cs);
    removed = unlink_task_locked(t);
    LeaveCriticalSection(&g_mt_cs);
    if (removed) free_mt_task(t);
    else {
      InterlockedExchange(&t->abandoned, 1);
    }
    send_line(pipe, "ERR PostThreadMessage failed %lu", err);
    return;
  }

  wait = WaitForSingleObject(t->done, MT_WAIT_MS);
  if (wait == WAIT_OBJECT_0) {
    snprintf(result, sizeof(result), "%s", t->result);
    free_mt_task(t);
    send_line(pipe, "%s", result);
    return;
  }
  /* Timed out (e.g. game still loading / main thread stalled). */
  result[0] = '\0';
  EnterCriticalSection(&g_mt_cs);
  if (t->state == 0 && unlink_task_locked(t)) {
    free_mt_task(t);
    t = NULL;
  } else if (t->state == 2) {
    snprintf(result, sizeof(result), "%s", t->result);
    t->abandoned = 1;
  } else {
    t->abandoned = 1;
  }
  LeaveCriticalSection(&g_mt_cs);
  if (t && result[0]) {
    free_mt_task(t);
    send_line(pipe, "%s", result);
  } else {
    send_line(pipe, "ERR main thread invoke timeout");
  }
}

/* Guard raw READ/WRITE against unmapped or protected addresses: a bad pointer
 * must return an error line, never crash the host game process via an AV. */
static int range_accessible(unsigned long long addr, long size, int write)
{
  unsigned long long cur = addr;
  unsigned long long end = addr + (unsigned long long)size;
  while (cur < end) {
    MEMORY_BASIC_INFORMATION mbi;
    SIZE_T got = VirtualQuery((LPCVOID)(uintptr_t)cur, &mbi, sizeof(mbi));
    DWORD prot;
    unsigned long long base, region_end;
    if (got == 0 || mbi.State != MEM_COMMIT) return 0;
    if (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD)) return 0;
    prot = mbi.Protect & 0xFF;
    if (write) {
      if (prot != PAGE_READWRITE && prot != PAGE_EXECUTE_READWRITE &&
          prot != PAGE_WRITECOPY && prot != PAGE_EXECUTE_WRITECOPY) return 0;
    } else {
      if (prot == PAGE_EXECUTE) return 0;
    }
    base = (unsigned long long)(uintptr_t)mbi.BaseAddress;
    region_end = base + (unsigned long long)mbi.RegionSize;
    if (region_end <= cur) return 0;
    cur = region_end;
  }
  return 1;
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
  if (!range_accessible(addr, size, 0)) {
    send_line(pipe, "ERR bad READ address");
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

/* Batch raw reads: READS <count> <addr1> <size1> [<addrN> <sizeN>]...
 * Returns HEX with all chunks concatenated in order. Avoids thousands of
 * pipe round-trips when scanning large UI display lists. */
#define READS_MAX_CHUNKS 512
#define READS_MAX_BYTES 12000

static void handle_reads(HANDLE pipe, char *line)
{
  char *cur = line + 6; /* skip "READS " */
  char *tok = next_token(&cur);
  unsigned long long addrs[READS_MAX_CHUNKS];
  long sizes[READS_MAX_CHUNKS];
  long count, i, total = 0;
  char *out;
  int pos = 0;

  if (!tok) { send_line(pipe, "ERR bad READS"); return; }
  count = strtol(tok, NULL, 10);
  if (count <= 0 || count > READS_MAX_CHUNKS) {
    send_line(pipe, "ERR bad READS count");
    return;
  }
  for (i = 0; i < count; i++) {
    long s;
    tok = next_token(&cur);
    if (!tok) { send_line(pipe, "ERR bad READS args"); return; }
    addrs[i] = strtoull(tok, NULL, 16);
    tok = next_token(&cur);
    if (!tok) { send_line(pipe, "ERR bad READS args"); return; }
    s = strtol(tok, NULL, 10);
    if (s <= 0 || s > 4096 || total + s > READS_MAX_BYTES) {
      send_line(pipe, "ERR bad READS size");
      return;
    }
    if (!range_accessible(addrs[i], s, 0)) {
      send_line(pipe, "ERR bad READS address");
      return;
    }
    sizes[i] = s;
    total += s;
  }
  out = (char *)malloc((size_t)total * 2 + 16);
  if (!out) { send_line(pipe, "ERR out of memory"); return; }
  for (i = 0; i < count; i++) {
    unsigned char *buf = (unsigned char *)(uintptr_t)addrs[i];
    long j;
    for (j = 0; j < sizes[i]; j++) {
      pos += snprintf(out + pos, (size_t)total * 2 + 16 - (size_t)pos, "%02x", buf[j]);
    }
  }
  send_line(pipe, "HEX %s", out);
  free(out);
}

static void handle_write(HANDLE pipe, const char *line)
{
  unsigned long long addr;
  char type;
  char value[128];
  long wsize;
  if (sscanf(line, "WRITE %llx %c %127s", &addr, &type, value) != 3) {
    send_line(pipe, "ERR bad WRITE");
    return;
  }
  wsize = (type == 'D') ? 8 : (type == 'I') ? 8 : (type == 'B') ? 1 : -1;
  if (wsize < 0) { send_line(pipe, "ERR bad WRITE type"); return; }
  if (!range_accessible(addr, wsize, 1)) {
    send_line(pipe, "ERR bad WRITE address");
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
          ensure_main_hook(); /* best effort; retried on first MINVOKE */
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
      } else if (strncmp(line, "TYPEOBJ ", 8) == 0) {
        /* 返回 MonoClass 对应的 System.Type (MonoReflectionType*) */
        void *cls = (void *)(uintptr_t)strtoull(line + 8, NULL, 16);
        void *tobj = NULL;
        if (cls && p_class_get_type && p_type_get_object) {
          void *type = p_class_get_type(cls);
          if (type) tobj = p_type_get_object(g_domain, type);
        }
        send_line(pipe, "PTR %llx", (unsigned long long)(uintptr_t)tobj);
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
      } else if (strncmp(line, "MINVOKE ", 8) == 0) {
        handle_minvoke(pipe, line + 8);
      } else if (strncmp(line, "OBJCLASS ", 9) == 0) {
        void *obj = (void *)(uintptr_t)strtoull(line + 9, NULL, 16);
        void *cls = (obj && p_object_get_class) ? p_object_get_class(obj) : NULL;
        send_line(pipe, cls ? "PTR %llx" : "ERR object class not found",
                  (unsigned long long)(uintptr_t)cls);
      } else if (strncmp(line, "HOOKSTAT", 8) == 0) {
        int installed = ensure_main_hook();
        send_line(pipe, "OK hook=%d tid=%lu", installed ? 1 : 0,
                  (unsigned long)g_main_tid);
      } else if (strncmp(line, "READ ", 5) == 0) {
        handle_read(pipe, line);
      } else if (strncmp(line, "READS ", 6) == 0) {
        handle_reads(pipe, line);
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
    g_module = hModule;
    InitializeCriticalSection(&g_mt_cs);
    g_mt_cs_ready = 1;
    DisableThreadLibraryCalls(hModule);
    th = CreateThread(NULL, 0, pipe_thread, NULL, 0, NULL);
    if (th) CloseHandle(th);
  } else if (reason == DLL_PROCESS_DETACH) {
    InterlockedExchange(&g_running, 0);
  }
  return TRUE;
}
