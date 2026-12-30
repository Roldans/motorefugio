using System.Security.Cryptography;
using Microsoft.AspNetCore.Authentication;
using Microsoft.AspNetCore.Authentication.Cookies;
using Microsoft.AspNetCore.DataProtection;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Data.Entities;
using MotoRefugio.Web.Domain;

namespace MotoRefugio.Web.Auth;

/// <summary>Keeps authentication tickets in the database; the cookie holds only the opaque key.</summary>
public sealed class DbTicketStore(
    IServiceScopeFactory scopeFactory,
    IDataProtectionProvider dataProtection,
    TimeProvider time) : ITicketStore
{
    public const string Purpose = "MotoRefugio.Session.Ticket.v1";

    private readonly IDataProtector _protector = dataProtection.CreateProtector(Purpose);

    public async Task<string> StoreAsync(AuthenticationTicket ticket)
    {
        ArgumentNullException.ThrowIfNull(ticket);
        var row = ToRow(Tokens.NewToken(), ticket);
        using var scope = scopeFactory.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        db.Set<Session>().Add(row);
        await db.SaveChangesAsync().ConfigureAwait(false);
        return row.Key;
    }

    /// <summary>
    /// Updates a live session of the same account under its key. A row that is gone (ended, expired or removed)
    /// is never created again, and a ticket of another account never overwrites an existing row.
    /// </summary>
    public async Task RenewAsync(string key, AuthenticationTicket ticket)
    {
        ArgumentNullException.ThrowIfNull(ticket);
        if (!Tokens.IsWellFormed(key))
        {
            throw new ArgumentException("The session key is not valid.", nameof(key));
        }

        var row = ToRow(key, ticket);
        using var scope = scopeFactory.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        await db.Set<Session>()
            .Where(s => s.Key == key && s.AccountId == row.AccountId)
            .ExecuteUpdateAsync(set => set
                .SetProperty(s => s.AccountId, row.AccountId)
                .SetProperty(s => s.SignInKind, row.SignInKind)
                .SetProperty(s => s.Ticket, row.Ticket)
                .SetProperty(s => s.ExpiresAt, row.ExpiresAt))
            .ConfigureAwait(false);
    }

    public async Task<AuthenticationTicket?> RetrieveAsync(string key)
    {
        if (!Tokens.IsWellFormed(key))
        {
            return null;
        }

        using var scope = scopeFactory.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        var row = await db.Set<Session>().AsNoTracking().FirstOrDefaultAsync(s => s.Key == key).ConfigureAwait(false);
        if (row is null)
        {
            return null;
        }

        if (row.ExpiresAt <= time.GetUtcNow())
        {
            await db.Set<Session>().Where(s => s.Key == key).ExecuteDeleteAsync().ConfigureAwait(false);
            return null;
        }

        try
        {
            var ticket = TicketSerializer.Default.Deserialize(_protector.Unprotect(row.Ticket));
            return ticket is not null && AuthClaims.GetAccountId(ticket.Principal) == row.AccountId ? ticket : null;
        }
        catch (Exception ex) when (ex is CryptographicException or InvalidOperationException or FormatException or EndOfStreamException)
        {
            return null;
        }
    }

    public async Task RemoveAsync(string key)
    {
        if (!Tokens.IsWellFormed(key))
        {
            return;
        }

        using var scope = scopeFactory.CreateScope();
        var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
        await db.Set<Session>().Where(s => s.Key == key).ExecuteDeleteAsync().ConfigureAwait(false);
    }

    private Session ToRow(string key, AuthenticationTicket ticket)
    {
        var accountId = AuthClaims.GetAccountId(ticket.Principal)
            ?? throw new InvalidOperationException("The ticket has no account id claim.");
        var kind = AuthClaims.GetSignInKind(ticket.Principal)
            ?? throw new InvalidOperationException("The ticket has no sign-in kind claim.");
        return new Session
        {
            Key = key,
            AccountId = accountId,
            SignInKind = kind,
            Ticket = _protector.Protect(TicketSerializer.Default.Serialize(ticket)),
            ExpiresAt = ticket.Properties.ExpiresUtc ?? time.GetUtcNow().Add(SessionService.Lifetime),
        };
    }
}
