using Microsoft.AspNetCore.DataProtection;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Cli;
using MotoRefugio.Web.Configuration;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Domain;

if (CommandRunner.IsVerb(args))
{
    return RunVerb(args);
}

var builder = WebApplication.CreateBuilder(args);
builder.Services.AddRazorPages();
builder.Services.AddAppOptions(builder.Configuration);
builder.Services.AddClock(builder.Configuration, builder.Environment);
builder.Services.AddDbContext<AppDbContext>(options =>
    options.UseNpgsql(builder.Configuration.GetConnectionString("Main")));
builder.Services.AddDataProtection().PersistKeysToDbContext<AppDbContext>();

var app = builder.Build();
app.MapRazorPages();
app.Run();
return 0;

static int RunVerb(string[] args)
{
    var environmentName = Environment.GetEnvironmentVariable("ASPNETCORE_ENVIRONMENT")
        ?? Environment.GetEnvironmentVariable("DOTNET_ENVIRONMENT")
        ?? Environments.Production;

    // Same providers as the web host, without starting Kestrel.
    var builder = Host.CreateApplicationBuilder(new HostApplicationBuilderSettings
    {
        Args = [],
        EnvironmentName = environmentName,
    });
    return CommandRunner.Run(args, builder.Configuration, builder.Environment.EnvironmentName, Console.Out, Console.Error);
}

// Exposes the entry point to WebApplicationFactory<Program> in the integration tests.
public partial class Program { }
