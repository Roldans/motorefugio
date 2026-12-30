using System.Collections.Concurrent;
using Microsoft.AspNetCore.Mvc.Filters;

namespace MotoRefugio.Web.Auth;

/// <summary>Marks a page whose requests are never activity, even from a signed-in browser (the unsubscribe page).</summary>
[AttributeUsage(AttributeTargets.Class)]
public sealed class NotActivityAttribute : Attribute;

/// <summary>Counts every POST by a signed-in account as activity (FR-012), except on pages marked <see cref="NotActivityAttribute"/>.</summary>
public sealed class ActivityPageFilter(ActivityTracker tracker) : IAsyncPageFilter
{
    private static readonly ConcurrentDictionary<Type, bool> NotActivityByType = new();

    public Task OnPageHandlerSelectionAsync(PageHandlerSelectedContext context) => Task.CompletedTask;

    public async Task OnPageHandlerExecutionAsync(PageHandlerExecutingContext context, PageHandlerExecutionDelegate next)
    {
        ArgumentNullException.ThrowIfNull(context);
        ArgumentNullException.ThrowIfNull(next);
        var http = context.HttpContext;
        if (HttpMethods.IsPost(http.Request.Method)
            && !NotActivityByType.GetOrAdd(context.HandlerInstance.GetType(), t => t.IsDefined(typeof(NotActivityAttribute), true))
            && http.User.Identity?.IsAuthenticated == true
            && AuthClaims.GetAccountId(http.User) is { } accountId)
        {
            await tracker.RecordAsync(accountId, http.RequestAborted).ConfigureAwait(false);
        }

        await next().ConfigureAwait(false);
    }
}
