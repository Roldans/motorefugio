using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using MotoRefugio.Web.Data.Entities;

namespace MotoRefugio.Web.Data.Configurations;

public class StayRecordConfiguration : IEntityTypeConfiguration<StayRecord>
{
    public void Configure(EntityTypeBuilder<StayRecord> builder)
    {
        builder.HasKey(s => s.Id);
        builder.HasOne<Account>().WithMany().HasForeignKey(s => s.HostId).OnDelete(DeleteBehavior.Cascade);
        builder.HasOne<Account>().WithMany().HasForeignKey(s => s.TravellerId).OnDelete(DeleteBehavior.Cascade);
        builder.HasIndex(s => s.HostId);
        builder.HasIndex(s => s.TravellerId);
        builder.ToTable(t => t.HasCheckConstraint("ck_stay_record_dates", "departure_on > arrival_on"));
    }
}
