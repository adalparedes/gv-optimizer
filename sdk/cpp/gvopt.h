// GV Optimizer — SDK header-only en C++ (Unreal, motores propios, SDL, raylib...).
//
//   #include "gvopt.h"
//   gvopt::init();                                    // una vez al arrancar
//   gvopt::frame(dt_ms, draw_calls, triangles);       // una vez por frame
//   { GVOPT_SCOPE("shader", "CompilePSO Water"); compile(); }
//   gvopt::log("error", "Textura no encontrada");
//   gvopt::mark("nivel_2");
//
// Unreal: llama a gvopt::frame(DeltaSeconds*1000) desde el Tick de tu GameInstance/Subsystem y
// usa GVOPT_SCOPE en cargas (LoadObject, StreamableManager), spawns y compilación de PSO.
// Si compilas con GVOPT_DISABLE todas las llamadas desaparecen.
#pragma once
#include <chrono>
#include <cstdio>
#include <string>

#ifndef GVOPT_DISABLE
#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#pragma comment(lib, "ws2_32.lib")
typedef SOCKET gvopt_sock_t;
#else
#include <arpa/inet.h>
#include <sys/socket.h>
#include <unistd.h>
typedef int gvopt_sock_t;
#endif
#endif

namespace gvopt {

#ifndef GVOPT_DISABLE
namespace detail {
inline gvopt_sock_t& sock() { static gvopt_sock_t s = (gvopt_sock_t)-1; return s; }
inline sockaddr_in& addr() { static sockaddr_in a{}; return a; }

inline std::string esc(const char* s) {
    std::string o;
    for (; s && *s && o.size() < 600; ++s) {
        char c = *s;
        if (c == '"' || c == '\\') { o += '\\'; o += c; }
        else if (c == '\n') o += "\\n";
        else if ((unsigned char)c >= 32) o += c;
    }
    return o;
}
}  // namespace detail

inline void init(const char* host = "127.0.0.1", unsigned short port = 7777) {
#ifdef _WIN32
    WSADATA w; WSAStartup(MAKEWORD(2, 2), &w);
#endif
    detail::sock() = socket(AF_INET, SOCK_DGRAM, 0);
    detail::addr().sin_family = AF_INET;
    detail::addr().sin_port = htons(port);
    inet_pton(AF_INET, host, &detail::addr().sin_addr);
}

inline void send_raw(const std::string& json) {
    if (detail::sock() == (gvopt_sock_t)-1) return;
    sendto(detail::sock(), json.c_str(), (int)json.size(), 0, (sockaddr*)&detail::addr(), sizeof(sockaddr_in));
}

inline void frame(double dt_ms, long long draw_calls = -1, long long triangles = -1, double gpu_ms = -1) {
    char b[200];
    std::snprintf(b, sizeof b, "{\"t\":\"frame\",\"dt\":%.3f", dt_ms);
    std::string s = b;
    if (draw_calls >= 0) { std::snprintf(b, sizeof b, ",\"draw\":%lld", draw_calls); s += b; }
    if (triangles >= 0) { std::snprintf(b, sizeof b, ",\"tris\":%lld", triangles); s += b; }
    if (gpu_ms >= 0) { std::snprintf(b, sizeof b, ",\"gpu_ms\":%.3f", gpu_ms); s += b; }
    send_raw(s + "}");
}

inline void event(const char* cat, const char* name, double ms) {
    char b[48]; std::snprintf(b, sizeof b, "%.3f", ms);
    send_raw("{\"t\":\"event\",\"cat\":\"" + detail::esc(cat) + "\",\"name\":\"" + detail::esc(name) + "\",\"ms\":" + b + "}");
}

inline void log(const char* level, const char* msg) {
    send_raw("{\"t\":\"log\",\"level\":\"" + detail::esc(level) + "\",\"msg\":\"" + detail::esc(msg) + "\"}");
}

inline void mark(const char* name) { send_raw("{\"t\":\"mark\",\"name\":\"" + detail::esc(name) + "\"}"); }

struct Scope {
    const char *cat, *name;
    std::chrono::steady_clock::time_point t0 = std::chrono::steady_clock::now();
    Scope(const char* c, const char* n) : cat(c), name(n) {}
    ~Scope() { event(cat, name, std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count()); }
};
#define GVOPT_CAT2(a, b) a##b
#define GVOPT_CAT(a, b) GVOPT_CAT2(a, b)
#define GVOPT_SCOPE(cat, name) ::gvopt::Scope GVOPT_CAT(_gvopt_scope_, __LINE__)(cat, name)

#else  // GVOPT_DISABLE
inline void init(const char* = nullptr, unsigned short = 0) {}
inline void frame(double, long long = -1, long long = -1, double = -1) {}
inline void event(const char*, const char*, double) {}
inline void log(const char*, const char*) {}
inline void mark(const char*) {}
#define GVOPT_SCOPE(cat, name)
#endif

}  // namespace gvopt
