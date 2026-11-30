from rest_framework.routers import SimpleRouter

from .views import HospitalPurchaserViewSet, HospitalRoleViewSet, HospitalViewSet, OrgUnitViewSet, UnitMembershipViewSet

router = SimpleRouter()
router.register("hospitals", HospitalViewSet, basename="hospital")
router.register("units", OrgUnitViewSet, basename="unit")
router.register("memberships", UnitMembershipViewSet, basename="membership")
router.register("local-managers", HospitalRoleViewSet, basename="local-manager")
router.register("purchasers", HospitalPurchaserViewSet, basename="purchaser")

urlpatterns = router.urls
