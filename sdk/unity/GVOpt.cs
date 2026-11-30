// GV Optimizer — SDK para Unity (2020.3+). Arrastra este script a un GameObject de la primera escena.
// Envía por UDP: frametime, draw calls, SetPass, triángulos, GC por frame, memoria, logs/excepciones,
// cambios de escena y operaciones que midas con GVOpt.Measure(...).
//
//   using (GVOpt.Measure("asset", "Boss_Prefab")) { Instantiate(prefab); }
//   GVOpt.WarmupShaders(miShaderVariantCollection);     // mide la precompilación de shaders
//   GVOpt.Event("animation", "Boss_Attack", ms);
//   GVOpt.Mark("inicio_jefe");
//
// Nota: los contadores de render (draw calls, etc.) dan valores completos en el Editor y en
// "Development Build". En builds release algunos devuelven -1.
using System;
using System.Diagnostics;
using System.Globalization;
using System.Net.Sockets;
using System.Text;
using Unity.Profiling;
using UnityEngine;
using UnityEngine.SceneManagement;
using Debug = UnityEngine.Debug;

public class GVOpt : MonoBehaviour
{
    public string host = "127.0.0.1";
    public int port = 7777;
    public bool sendFrames = true;
    public bool captureLogs = true;
    [Tooltip("Desactiva el SDK en builds release")] public bool onlyDevelopmentBuilds = false;

    static UdpClient udp;
    static GVOpt inst;
    static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

    ProfilerRecorder drawCalls, setPass, tris, batches, gcAlloc, mainThread;
    readonly Stopwatch sceneTimer = new Stopwatch();

    void Awake()
    {
        if (inst != null || (onlyDevelopmentBuilds && !Debug.isDebugBuild)) { Destroy(gameObject); return; }
        inst = this;
        DontDestroyOnLoad(gameObject);
        try { udp = new UdpClient(); udp.Connect(host, port); } catch (Exception) { udp = null; }
        if (captureLogs) Application.logMessageReceivedThreaded += OnLog;
        SceneManager.sceneLoaded += (s, m) => { Event("scene", s.name, sceneTimer.Elapsed.TotalMilliseconds); Mark("escena_" + s.name); };
        SceneManager.sceneUnloaded += s => sceneTimer.Restart();
        Mark("inicio " + Application.productName + " " + Application.version);
    }

    void OnEnable()
    {
        drawCalls = ProfilerRecorder.StartNew(ProfilerCategory.Render, "Draw Calls Count");
        setPass = ProfilerRecorder.StartNew(ProfilerCategory.Render, "SetPass Calls Count");
        tris = ProfilerRecorder.StartNew(ProfilerCategory.Render, "Triangles Count");
        batches = ProfilerRecorder.StartNew(ProfilerCategory.Render, "Batches Count");
        gcAlloc = ProfilerRecorder.StartNew(ProfilerCategory.Memory, "GC Allocated In Frame");
        mainThread = ProfilerRecorder.StartNew(ProfilerCategory.Internal, "Main Thread", 1);
    }

    void OnDisable()
    {
        drawCalls.Dispose(); setPass.Dispose(); tris.Dispose(); batches.Dispose(); gcAlloc.Dispose(); mainThread.Dispose();
    }

    void OnDestroy()
    {
        if (inst == this) Application.logMessageReceivedThreaded -= OnLog;
    }

    static long V(ProfilerRecorder r) => r.Valid ? r.LastValue : -1;

    void LateUpdate()
    {
        if (!sendFrames || udp == null) return;
        var sb = new StringBuilder(220);
        sb.Append("{\"t\":\"frame\",\"dt\":").Append(F(Time.unscaledDeltaTime * 1000f));
        sb.Append(",\"draw\":").Append(V(drawCalls));
        sb.Append(",\"setpass\":").Append(V(setPass));
        sb.Append(",\"batches\":").Append(V(batches));
        sb.Append(",\"tris\":").Append(V(tris));
        sb.Append(",\"gc_kb\":").Append(F(V(gcAlloc) / 1024f));
        if (mainThread.Valid) sb.Append(",\"main_ms\":").Append(F(mainThread.LastValue / 1e6f));
        sb.Append(",\"mem_mb\":").Append(F(GC.GetTotalMemory(false) / 1048576f));
        sb.Append('}');
        Send(sb.ToString());
    }

    void OnLog(string msg, string stack, LogType type)
    {
        string level = type == LogType.Exception ? "exception" : type == LogType.Error || type == LogType.Assert ? "error"
                     : type == LogType.Warning ? "warning" : "info";
        if (level == "info") return;
        string first = stack;
        if (!string.IsNullOrEmpty(stack)) { int i = stack.IndexOf('\n'); if (i > 0) first = stack.Substring(0, i); }
        Send("{\"t\":\"log\",\"level\":\"" + level + "\",\"msg\":\"" + Esc(msg) + "\",\"at\":\"" + Esc(first) + "\"}");
    }

    // ---------- API pública ----------
    public static void Event(string cat, string name, double ms) =>
        Send("{\"t\":\"event\",\"cat\":\"" + Esc(cat) + "\",\"name\":\"" + Esc(name) + "\",\"ms\":" + F(ms) + "}");

    public static void Log(string level, string msg) =>
        Send("{\"t\":\"log\",\"level\":\"" + Esc(level) + "\",\"msg\":\"" + Esc(msg) + "\"}");

    public static void Mark(string name) => Send("{\"t\":\"mark\",\"name\":\"" + Esc(name) + "\"}");

    public static Scope Measure(string cat, string name) => new Scope(cat, name);

    public static void WarmupShaders(ShaderVariantCollection svc)
    {
        using (Measure("shader", "WarmUp " + svc.name + " (" + svc.variantCount + " variantes)")) svc.WarmUp();
    }

    public readonly struct Scope : IDisposable
    {
        readonly string cat, name; readonly long start;
        public Scope(string c, string n) { cat = c; name = n; start = Stopwatch.GetTimestamp(); }
        public void Dispose() => Event(cat, name, (Stopwatch.GetTimestamp() - start) * 1000.0 / Stopwatch.Frequency);
    }

    static void Send(string json)
    {
        if (udp == null) return;
        try { var b = Encoding.UTF8.GetBytes(json); udp.Send(b, b.Length); } catch (Exception) { }
    }

    static string F(double v) => v.ToString("0.###", Inv);
    static string F(float v) => v.ToString("0.###", Inv);

    static string Esc(string s)
    {
        if (string.IsNullOrEmpty(s)) return "";
        var sb = new StringBuilder(s.Length + 8);
        foreach (char c in s)
        {
            switch (c)
            {
                case '"': sb.Append("\\\""); break;
                case '\\': sb.Append("\\\\"); break;
                case '\n': sb.Append("\\n"); break;
                case '\r': break;
                case '\t': sb.Append("\\t"); break;
                default: if (c < 32) sb.Append(' '); else sb.Append(c); break;
            }
        }
        return sb.Length > 600 ? sb.ToString(0, 600) : sb.ToString();
    }
}
