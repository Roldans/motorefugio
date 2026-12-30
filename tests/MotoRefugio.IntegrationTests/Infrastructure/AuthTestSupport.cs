using System.Net;
using Microsoft.AspNetCore.Authentication;
using Microsoft.AspNetCore.Authentication.Cookies;
using Microsoft.AspNetCore.DataProtection;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Options;
using Microsoft.Net.Http.Headers;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using Xunit;

namespace MotoRefugio.IntegrationTests.Infrastructure;

public sealed class LenientSignInFactory : AppFactory
{
    protected override void ConfigureWebHost(Microsoft.AspNetCore.Hosting.IWebHostBuilder builder)
    {
        base.ConfigureWebHost(builder);
        builder.UseSetting("RateLimiting:SignInPerIpPermits", "1000");
    }
}

public sealed class StrictSignInFactory : AppFactory
{
    protected override void ConfigureWebHost(Microsoft.AspNetCore.Hosting.IWebHostBuilder builder)
    {
        base.ConfigureWebHost(builder);
        builder.UseSetting("RateLimiting:SignInPerIpPermits", "3");
    }
}

public static class AuthTestSupport
{
    private const string SessionIdClaim = "Microsoft.AspNetCore.Authentication.Cookies-SessionId";

    public static async Task<Account> AddAccountAsync(AppFactory factory, Action<AccountBuilder>? configure = null)
    {
        var builder = new AccountBuilder(factory.Time);
        configure?.Invoke(builder);
        await using var db = factory.CreateDbContext();
        return await builder.InsertAsync(db, TestContext.Current.CancellationToken);
    }

    public static async Task<string> CreateLinkAsync(AppFactory factory, Account account, string kind, string? target = null)
    {
        using var scope = factory.Services.CreateScope();
        var links = scope.ServiceProvider.GetRequiredService<SignInLinkService>();
        var ct = TestContext.Current.CancellationToken;
        return kind == SignInKinds.Magic
            ? await links.CreateMagicAsync(account, target, account.InterfaceLanguage, ct)
            : await links.CreateEmailLinkAsync(account, target, ct);
    }

    public static async Task<HttpResponseMessage> SignInAsync(
        AppFactory factory, FormClient client, Account account, string kind = SignInKinds.Magic)
    {
        var token = await CreateLinkAsync(factory, account, kind);
        return await client.GetAsync("/s/" + token, TestContext.Current.CancellationToken);
    }

    public static SetCookieHeaderValue? SessionCookie(HttpResponseMessage response)
    {
        if (!response.Headers.TryGetValues("Set-Cookie", out var values))
        {
            return null;
        }

        return values.Select(v => SetCookieHeaderValue.Parse(v))
            .FirstOrDefault(c => string.Equals(c.Name.Value, AuthRegistration.CookieName, StringComparison.Ordinal));
    }

    public static string SessionKeyFromCookie(AppFactory factory, string cookieValue)
    {
        var options = factory.Services.GetRequiredService<IOptionsMonitor<CookieAuthenticationOptions>>()
            .Get(AuthRegistration.Scheme);
        var ticket = options.TicketDataFormat.Unprotect(cookieValue)
            ?? throw new InvalidOperationException("The session cookie could not be unprotected.");
        return ticket.Principal.FindFirst(SessionIdClaim)?.Value
            ?? throw new InvalidOperationException("The session cookie carries no session key.");
    }

    public static AuthenticationTicket ReadTicket(AppFactory factory, Session row)
    {
        var protector = factory.Services.GetRequiredService<IDataProtectionProvider>().CreateProtector(DbTicketStore.Purpose);
        return TicketSerializer.Default.Deserialize(protector.Unprotect(row.Ticket))
            ?? throw new InvalidOperationException("The stored ticket could not be read.");
    }

    public static async Task<List<Session>> SessionsAsync(AppFactory factory, long? accountId = null)
    {
        await using var db = factory.CreateDbContext();
        var query = db.Set<Session>().AsNoTracking();
        if (accountId is { } id)
        {
            query = query.Where(s => s.AccountId == id);
        }

        return await query.ToListAsync(TestContext.Current.CancellationToken);
    }

    public static async Task<Account> ReloadAsync(AppFactory factory, long id)
    {
        await using var db = factory.CreateDbContext();
        return await db.Set<Account>().AsNoTracking().SingleAsync(a => a.Id == id, TestContext.Current.CancellationToken);
    }

    public static async Task<bool> IsSignedInAsync(FormClient client, string language = "es")
    {
        using var response = await client.GetAsync($"/{language}/", TestContext.Current.CancellationToken);
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var html = await response.Content.ReadAsStringAsync(TestContext.Current.CancellationToken);
        return html.Contains($"action=\"/{language}/signout/\"", StringComparison.Ordinal);
    }
}
