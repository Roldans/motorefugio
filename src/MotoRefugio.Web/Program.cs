var builder = WebApplication.CreateBuilder(args);
builder.Services.AddRazorPages();

var app = builder.Build();
app.MapRazorPages();
app.Run();

// Exposes the entry point to WebApplicationFactory<Program> in the integration tests.
public partial class Program { }
