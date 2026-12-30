using System.Globalization;
using System.Threading.RateLimiting;
using Microsoft.AspNetCore.RateLimiting;
using Microsoft.Extensions.Options;
using MotoRefugio.Web.Configuration;

namespace MotoRefugio.Web.Web;

public static class RateLimitPolicies
{
    public const string SignIn = "signin";

    public const string Report = "report";
}

public static class RateLimitingRegistration
{
    /// <summary>Per-IP fixed windows on POST only; a GET is never limited.</summary>
    public static IServiceCollection AddAppRateLimiting(this IServiceCollection services)
    {
        services.AddRateLimiter();
        services.AddOptions<RateLimiterOptions>().Configure<IOptions<RateLimitingOptions>>((limiter, settings) =>
        {
            var values = settings.Value;
            limiter.RejectionStatusCode = StatusCodes.Status429TooManyRequests;
            limiter.OnRejected = async (context, token) =>
            {
                var response = context.HttpContext.Response;
                response.StatusCode = StatusCodes.Status429TooManyRequests;
                if (context.Lease.TryGetMetadata(MetadataName.RetryAfter, out var retryAfter))
                {
                    response.Headers.RetryAfter = ((int)Math.Ceiling(retryAfter.TotalSeconds)).ToString(CultureInfo.InvariantCulture);
                }

                response.ContentType = "text/plain; charset=utf-8";
                await response.WriteAsync("Too many requests. Try again later.", token).ConfigureAwait(false);
            };
            limiter.AddPolicy(RateLimitPolicies.SignIn, http => PostOnlyPerIp(http, values.SignInPerIpPermits, values.WindowSeconds));
            limiter.AddPolicy(RateLimitPolicies.Report, http => PostOnlyPerIp(http, values.ReportPerIpPermits, values.WindowSeconds));
        });
        return services;
    }

    private static RateLimitPartition<string> PostOnlyPerIp(HttpContext http, int permits, int windowSeconds)
    {
        if (!HttpMethods.IsPost(http.Request.Method))
        {
            return RateLimitPartition.GetNoLimiter("not-post");
        }

        var ip = http.Connection.RemoteIpAddress?.ToString() ?? "unknown";
        return RateLimitPartition.GetFixedWindowLimiter(ip, _ => new FixedWindowRateLimiterOptions
        {
            PermitLimit = permits,
            Window = TimeSpan.FromSeconds(windowSeconds),
            QueueLimit = 0,
            AutoReplenishment = true,
        });
    }
}
