using Microsoft.AspNetCore.Mvc.Filters;

namespace MotoRefugio.Web.Auth;

/// <summary>Counts every POST by a signed-in account as activity (FR-012).</summary>
public sealed class ActivityPageFilter(ActivityTracker tracker) : IAsyncPageFilter
{
    public Task OnPageHandlerSelectionAsync(PageHandlerSelectedContext context) => Task.CompletedTask;

    public async Task OnPageHandlerExecutionAsync(PageHandlerExecutingContext context, PageHandlerExecutionDelegate next)
    {
        ArgumentNullException.ThrowIfNull(context);
        ArgumentNullException.ThrowIfNull(next);
        var http = context.HttpContext;
        if (HttpMethods.IsPost(http.Request.Method)
            && http.User.Identity?.IsAuthenticated == true
            && AuthClaims.GetAccountId(http.User) is { } accountId)
        {
            await tracker.RecordAsync(accountId, http.RequestAborted).ConfigureAwait(false);
        }

        await next().ConfigureAwait(false);
    }
}
