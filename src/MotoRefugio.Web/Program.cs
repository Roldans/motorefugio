using System.Globalization;
using Microsoft.AspNetCore.DataProtection;
using Microsoft.AspNetCore.Localization;
using Microsoft.AspNetCore.Localization.Routing;
using Microsoft.AspNetCore.StaticFiles;
using Microsoft.EntityFrameworkCore;
using MotoRefugio.Web.Auth;
using MotoRefugio.Web.Cli;
using MotoRefugio.Web.Configuration;
using MotoRefugio.Web.Data;
using MotoRefugio.Web.Domain;
using MotoRefugio.Web.Jobs;
using MotoRefugio.Web.Mail;
using MotoRefugio.Web.Web;

if (CommandRunner.IsVerb(args))
{
    return RunVerb(args);
}

var builder = WebApplication.CreateBuilder(args);
builder.Logging.AddFilter("Microsoft.AspNetCore.Hosting.Diagnostics", LogLevel.Warning);
builder.Services.AddRazorPages(options =>
    {
        options.Conventions.Add(new LanguageRouteConvention());
        options.Conventions.AuthorizeAreaFolder(
            ModeratorAuthorization.ModeratorArea, "/", ModeratorAuthorization.ModeratorPolicy);
    })
    .AddViewLocalization()
    .AddMvcOptions(options => options.Filters.Add<ActivityPageFilter>());
builder.Services.AddLocalization(options => options.ResourcesPath = "Resources");
builder.Services.Configure<RequestLocalizationOptions>(options =>
{
    var cultures = SupportedLanguages.All.Select(l => new CultureInfo(l)).ToList();
    options.DefaultRequestCulture = new RequestCulture(SupportedLanguages.Default);
    options.SupportedCultures = cultures;
    options.SupportedUICultures = cultures;
    options.RequestCultureProviders.Clear();
    options.RequestCultureProviders.Add(new RouteDataRequestCultureProvider
    {
        RouteDataStringKey = SupportedLanguages.RouteKey,
        UIRouteDataStringKey = SupportedLanguages.RouteKey,
    });
});
builder.Services.Configure<RouteOptions>(options =>
    options.ConstraintMap[SupportedLanguages.ConstraintName] = typeof(SupportedLanguageConstraint));
builder.Services.AddAppOptions(builder.Configuration);
builder.Services.AddClock(builder.Configuration, builder.Environment);
builder.Services.AddDbContext<AppDbContext>((services, options) =>
    options.UseNpgsql(services.GetRequiredService<IConfiguration>().GetConnectionString("Main")));
builder.Services.AddDataProtection().PersistKeysToDbContext<AppDbContext>();
builder.Services.AddAppAntiforgery();
builder.Services.AddEmailSender();
builder.Services.AddSingleton<EmailRenderer>();
builder.Services.AddAppAuthentication();
builder.Services.AddAppRateLimiting();
builder.Services.AddSingleton<TargetRouteTable>();
builder.Services.AddScoped<SignInLinkService>();
builder.Services.AddSingleton<UnsubscribeTokens>();
builder.Services.AddScoped<EmailLinkFactory>();
builder.Services.AddScoped<ActivityTracker>();
builder.Services.AddScoped<AbuseLog>();
builder.Services.AddSingleton<PendingSignup>();
builder.Services.AddScoped<MotoRefugio.Web.Accounts.SignupService>();
builder.Services.AddScoped<MotoRefugio.Web.Listings.ListingEmails>();
builder.Services.AddScoped<MotoRefugio.Web.Listings.ListingService>();
builder.Services.AddScoped<MotoRefugio.Web.Listings.ListingModerationService>();
builder.Services.AddScoped<MotoRefugio.Web.Accounts.TravellerSwitchService>();
builder.Services.AddScoped<MotoRefugio.Web.Accounts.TravellerService>();
builder.Services.AddScoped<MotoRefugio.Web.Requests.RequestEmails>();
builder.Services.AddScoped<MotoRefugio.Web.Requests.RequestService>();
builder.Services.AddJobs();

var app = builder.Build();
app.UseSecurityHeaders();
var staticContentTypes = new FileExtensionContentTypeProvider();
staticContentTypes.Mappings[".pmtiles"] = "application/octet-stream";
staticContentTypes.Mappings[".pbf"] = "application/x-protobuf";
app.UseStaticFiles(new StaticFileOptions { RequestPath = "/static", ContentTypeProvider = staticContentTypes });
app.UseRouting();
app.UseRequestLocalization();
app.UseRateLimiter();
app.UseMiddleware<FreshSignInMiddleware>();
app.UseAuthentication();
app.UseAuthorization();
app.MapGet("/", (HttpContext context) =>
{
    context.Response.Headers.Append("Vary", "Accept-Language");
    var language = SupportedLanguages.Pick(context.Request.Headers.AcceptLanguage.ToString());
    return Results.Redirect("/" + language + "/", permanent: false);
});
app.MapRazorPages();
await StartupGate.RunAsync(app.Services, CancellationToken.None);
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
