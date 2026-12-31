using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Authorization.Infrastructure;
using Microsoft.AspNetCore.Authorization.Policy;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Auth;

public static class ModeratorAuthorization
{
    public const string ModeratorPolicy = "Moderator";

    public const string ModeratorArea = "Moderation";

    public static void AddModeratorPolicy(AuthorizationOptions options)
        => options.AddPolicy(ModeratorPolicy, policy => policy
            .RequireAuthenticatedUser()
            .RequireClaim(AuthClaims.Moderator, "true"));

    internal static bool IsModeratorPolicy(AuthorizationPolicy policy)
        => policy.Requirements.OfType<ClaimsAuthorizationRequirement>()
            .Any(r => string.Equals(r.ClaimType, AuthClaims.Moderator, StringComparison.Ordinal));
}

/// <summary>
/// Answers a refused Moderator policy with a bare 403, the same for every non-moderator. The one exception is a
/// moderator in an email-link session (or in a magic-link session issued before the role was granted), who is sent to the sign-in page to ask for a magic link (FR-048).
/// Every other policy is handled by the default handler unchanged.
/// </summary>
public sealed class ModeratorAuthorizationResultHandler : IAuthorizationMiddlewareResultHandler
{
    private readonly AuthorizationMiddlewareResultHandler _default = new();

    public async Task HandleAsync(
        RequestDelegate next, HttpContext context, AuthorizationPolicy policy, PolicyAuthorizationResult authorizeResult)
    {
        ArgumentNullException.ThrowIfNull(next);
        ArgumentNullException.ThrowIfNull(context);
        ArgumentNullException.ThrowIfNull(policy);
        ArgumentNullException.ThrowIfNull(authorizeResult);
        if (!authorizeResult.Forbidden || !ModeratorAuthorization.IsModeratorPolicy(policy))
        {
            await _default.HandleAsync(next, context, policy, authorizeResult);
            return;
        }

        if (await NeedsMagicLinkAsync(context))
        {
            await AuthRegistration.RedirectToSignIn(context, context.Response, "moderator");
            return;
        }

        context.Response.StatusCode = StatusCodes.Status403Forbidden;
    }

    private static async Task<bool> NeedsMagicLinkAsync(HttpContext context)
    {
        if (AuthClaims.GetAccountId(context.User) is not { } id)
        {
            return false;
        }

        var kind = AuthClaims.GetSignInKind(context.User);
        var staleMagic = kind == SignInKinds.Magic && !AuthClaims.IsModerator(context.User);
        if (kind != SignInKinds.EmailLink && !staleMagic)
        {
            return false;
        }

        var db = context.RequestServices.GetRequiredService<AppDbContext>();
        return await db.Set<Account>().AsNoTracking()
            .AnyAsync(a => a.Id == id && a.IsModerator, context.RequestAborted);
    }
}
