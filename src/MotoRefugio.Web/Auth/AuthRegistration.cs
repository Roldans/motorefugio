using Microsoft.AspNetCore.Authentication;
using Microsoft.AspNetCore.Authentication.Cookies;
using Microsoft.AspNetCore.Authorization;
using Microsoft.Extensions.Options;
using MotoRefugio.Web.Web;

namespace MotoRefugio.Web.Auth;

public static class AuthRegistration
{
    public const string Scheme = "mr_session";

    public const string CookieName = "mr_session";

    public static IServiceCollection AddAppAuthentication(this IServiceCollection services)
    {
        services.AddAuthentication(Scheme).AddCookie(Scheme, options =>
        {
            options.Cookie.Name = CookieName;
            options.Cookie.HttpOnly = true;
            options.Cookie.SecurePolicy = CookieSecurePolicy.Always;
            options.Cookie.SameSite = SameSiteMode.Lax;
            options.Cookie.MaxAge = SessionService.Lifetime;
            options.ExpireTimeSpan = SessionService.Lifetime;
            options.SlidingExpiration = false;
            options.Events.OnRedirectToLogin = context => RedirectToSignIn(context.HttpContext, context.Response);
            options.Events.OnRedirectToAccessDenied = context => RedirectToSignIn(context.HttpContext, context.Response);
        });
        services.AddAuthorization(ModeratorAuthorization.AddModeratorPolicy);
        services.AddSingleton<IAuthorizationMiddlewareResultHandler, ModeratorAuthorizationResultHandler>();
        services.AddSingleton<DbTicketStore>();
        services.AddSingleton<ITicketStore>(sp => sp.GetRequiredService<DbTicketStore>());
        services.AddSingleton<IPostConfigureOptions<CookieAuthenticationOptions>, SessionStorePostConfigure>();
        services.AddScoped<SessionService>();
        return services;
    }

    internal static Task RedirectToSignIn(HttpContext context, HttpResponse response, string? reason = null)
    {
        var language = context.GetRouteValue(SupportedLanguages.RouteKey) as string;
        if (!SupportedLanguages.IsSupported(language))
        {
            language = SupportedLanguages.Pick(context.Request.Headers.AcceptLanguage.ToString());
        }

        var url = $"/{language}/signin/";
        var query = new List<string>();
        if (reason is not null)
        {
            query.Add("reason=" + Uri.EscapeDataString(reason));
        }

        var next = context.Request.Path + context.Request.QueryString;
        if (HttpMethods.IsGet(context.Request.Method) && TargetPaths.IsValidShape(next))
        {
            query.Add("next=" + Uri.EscapeDataString(next));
        }

        if (query.Count > 0)
        {
            url += "?" + string.Join('&', query);
        }

        response.Redirect(url);
        return Task.CompletedTask;
    }

    private sealed class SessionStorePostConfigure(DbTicketStore store, TimeProvider time)
        : IPostConfigureOptions<CookieAuthenticationOptions>
    {
        public void PostConfigure(string? name, CookieAuthenticationOptions options)
        {
            if (name != Scheme)
            {
                return;
            }

            options.SessionStore = store;
            options.TimeProvider = time;
        }
    }
}
