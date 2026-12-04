# admin.py:
# 1) Purani AIUsageAdmin class (poori) ko is se REPLACE karein:
from django.contrib import admin
from .models import AIUsage

@admin.register(AIUsage)
class AIUsageAdmin(admin.ModelAdmin):
    """TaxBuddy Umair AI cost monitor. Read-only; totals for the filtered rows show at the top."""
    list_display = ("created", "endpoint", "status", "model", "input_tokens", "output_tokens",
                    "cache_read_tokens", "cost_usd", "latency_ms", "tools")
    list_filter = ("endpoint", "status", "model", "created")
    date_hierarchy = "created"
    search_fields = ("tools",)
    change_list_template = "admin/aiusage_change_list.html"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def get_urls(self):
        from django.urls import path
        return [path("report/", self.admin_site.admin_view(self.report_view), name="ai_report"),
                path("review/", self.admin_site.admin_view(self.review_view), name="ai_review"),
                path("review/<int:mid>/", self.admin_site.admin_view(self.review_detail_view),
                     name="ai_review_detail")] + super().get_urls()

    def review_view(self, request):
        from django.http import HttpResponse
        from django.template.response import TemplateResponse
        from . import ai_review
        try:
            days = max(1, min(int(request.GET.get("days", 7)), 365))
        except ValueError:
            days = 7
        r = ai_review.queue(days, request.GET.get("kind", "all"))
        if request.GET.get("format") == "csv":
            resp = HttpResponse(ai_review.as_csv(r), content_type="text/csv; charset=utf-8")
            resp["Content-Disposition"] = f'attachment; filename="ai_review_{days}d.csv"'
            return resp
        ctx = dict(self.admin_site.each_context(request), title="TaxBuddy Umair AI — review queue",
                   r=r, day_choices=(7, 30, 90), opts=self.model._meta)
        return TemplateResponse(request, "admin/ai_review.html", ctx)

    def review_detail_view(self, request, mid):
        from django.http import Http404
        from django.template.response import TemplateResponse
        from . import ai_review
        d = ai_review.detail(mid)
        if d is None:
            raise Http404
        ctx = dict(self.admin_site.each_context(request), title=f"Audit of answer #{mid}", d=d,
                   opts=self.model._meta)
        return TemplateResponse(request, "admin/ai_review_detail.html", ctx)

    def report_view(self, request):
        from django.template.response import TemplateResponse
        from . import ai_report
        try:
            days = max(1, min(int(request.GET.get("days", 7)), 365))
        except ValueError:
            days = 7
        ctx = dict(self.admin_site.each_context(request), title="TaxBuddy Umair AI — weekly report",
                   r=ai_report.build(days), opts=self.model._meta)
        return TemplateResponse(request, "admin/ai_report.html", ctx)

    def changelist_view(self, request, extra_context=None):
        resp = super().changelist_view(request, extra_context=extra_context)
        try:
            qs = resp.context_data["cl"].queryset
            resp.context_data["ai_totals"] = qs.aggregate(
                answers=Count("id"), cost=Sum("cost_usd"),
                inp=Sum("input_tokens"), out=Sum("output_tokens"),
                cread=Sum("cache_read_tokens"), cwrite=Sum("cache_write_tokens"))
        except (AttributeError, KeyError):
            pass
        return resp


# 2) admin.py ke END me ye add karein:

from .models import AIEvalRun, AIUsage


@admin.register(AIEvalRun)
class AIEvalRunAdmin(admin.ModelAdmin):
    """Golden Set exam results (manage.py ai_test). Newest first."""
    list_display = ("created", "model", "scope", "passed", "total", "score", "no_tool", "cost_usd", "note")
    list_filter = ("model",)
    readonly_fields = [f.name for f in AIEvalRun._meta.fields]

    def has_add_permission(self, request):
        return False