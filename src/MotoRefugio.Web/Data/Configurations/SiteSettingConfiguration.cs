using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class SiteSettingConfiguration : IEntityTypeConfiguration<SiteSetting>
{
    public void Configure(EntityTypeBuilder<SiteSetting> builder)
    {
        builder.HasKey(s => s.Id);
        builder.Property(s => s.Id).ValueGeneratedNever();
        builder.Property(s => s.TravellerRegistrationOpen).HasDefaultValue(false);
        builder.ToTable(t => t.HasCheckConstraint("ck_site_setting_single_row", "id = 1"));
        builder.HasData(new SiteSetting { Id = SiteSetting.SingleRowId, TravellerRegistrationOpen = false });
    }
}
