from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import (
    RequestAttachmentDetailView,
    RequestAttachmentListView,
    ApprovalChainView,
    ApprovalSignatureView,
    PreReviewSignatureView,
    MyExpertsView,
    MyUnitsView,
    PrintLogoView,
    PrintTemplateView,
    ReportExportView,
    ReportSummaryView,
    PurchaseRequestViewSet,
)

router = SimpleRouter()
router.register("requests", PurchaseRequestViewSet, basename="purchase-request")

urlpatterns = router.urls + [
    path("chains/<int:hospital_id>/", ApprovalChainView.as_view()),
    path("approvals/<int:pk>/signature/", ApprovalSignatureView.as_view()),
    path("pre-reviews/<int:pk>/signature/", PreReviewSignatureView.as_view()),
    path("print-templates/<int:hospital_id>/", PrintTemplateView.as_view()),
    path("print-templates/<int:hospital_id>/logo/", PrintLogoView.as_view()),
    path("my-units/", MyUnitsView.as_view()),
    path("my-experts/", MyExpertsView.as_view()),
    path("reports/summary/", ReportSummaryView.as_view()),
    path("reports/export/", ReportExportView.as_view()),
    path("requests/<int:pk>/attachments/", RequestAttachmentListView.as_view()),
    path("attachments/<int:pk>/", RequestAttachmentDetailView.as_view()),
]
