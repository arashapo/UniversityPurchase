from django.test import SimpleTestCase
from accounts.models import User


class RolePolicyTests(SimpleTestCase):
    def test_warehouse_keeper_is_an_approval_chain_assignment_not_account_role(self):
        values={value for value,_label in User.RequestedRole.choices}
        self.assertEqual(values,{"normal_user","purchaser"})
        self.assertNotIn("warehouse_keeper",values)
        self.assertNotIn("manager",values)
