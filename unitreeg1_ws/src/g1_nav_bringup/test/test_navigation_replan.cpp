#include <chrono>
#include <thread>
#include <string>
#include <gtest/gtest.h>
#include <behaviortree_cpp_v3/bt_factory.h>

#ifndef G1_REPLAN_TREE
#define G1_REPLAN_TREE "behavior_trees/navigate_to_pose_replan.xml"
#endif

struct ReplanFixture : testing::Test
{
  BT::BehaviorTreeFactory factory;
  int plans = 0, follows = 0, failures = 0;

  void SetUp() override
  {
    // Real Humble control/decorator nodes; actions are fake and cannot move a robot.
    factory.registerFromPlugin("libnav2_recovery_node_bt_node.so");
    factory.registerFromPlugin("libnav2_pipeline_sequence_bt_node.so");
    factory.registerFromPlugin("libnav2_rate_controller_bt_node.so");
    factory.registerSimpleAction("ComputePathToPose", [this](BT::TreeNode & node) {
      ++plans;
      EXPECT_EQ(node.getInput<std::string>("goal").value(), "selected_goal");
      node.setOutput("path", std::string("fresh_path"));
      return BT::NodeStatus::SUCCESS;
    }, {BT::InputPort<std::string>("goal"), BT::OutputPort<std::string>("path"),
      BT::InputPort<std::string>("planner_id")});
    factory.registerSimpleAction("FollowPath", [this](BT::TreeNode & node) {
      EXPECT_EQ(node.getInput<std::string>("path").value(), "fresh_path");
      return ++follows <= failures ? BT::NodeStatus::FAILURE : BT::NodeStatus::SUCCESS;
    }, {BT::InputPort<std::string>("path"), BT::InputPort<std::string>("controller_id"),
      BT::InputPort<std::string>("goal_checker_id")});
  }

  BT::Tree makeTree()
  {
    auto blackboard = BT::Blackboard::create();
    blackboard->set("goal", std::string("selected_goal"));
    return factory.createTreeFromFile(G1_REPLAN_TREE, blackboard);
  }

  BT::NodeStatus run(BT::Tree & tree)
  {
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(6);
    BT::NodeStatus status;
    do {
      status = tree.tickRoot();
      if (status != BT::NodeStatus::RUNNING) {return status;}
      std::this_thread::sleep_for(std::chrono::milliseconds(10));
    } while (std::chrono::steady_clock::now() < deadline);
    return status;
  }
};

TEST_F(ReplanFixture, TransientFailureWaitsThenReplansSameGoal)
{
  failures = 1;
  auto tree = makeTree();
  EXPECT_EQ(tree.tickRoot(), BT::NodeStatus::RUNNING);
  EXPECT_EQ(plans, 1);
  EXPECT_EQ(follows, 1);
  EXPECT_EQ(run(tree), BT::NodeStatus::SUCCESS);
  EXPECT_EQ(plans, 2);
  EXPECT_EQ(follows, 2);
}

TEST_F(ReplanFixture, PersistentCollisionStopsAfterThreeRetries)
{
  failures = 100;
  auto tree = makeTree();
  EXPECT_EQ(run(tree), BT::NodeStatus::FAILURE);
  EXPECT_EQ(plans, 4);
  EXPECT_EQ(follows, 4);
}

TEST_F(ReplanFixture, CancelDuringWaitDoesNotRestartActions)
{
  failures = 100;
  auto tree = makeTree();
  EXPECT_EQ(tree.tickRoot(), BT::NodeStatus::RUNNING);
  tree.haltTree();
  std::this_thread::sleep_for(std::chrono::milliseconds(1100));
  EXPECT_EQ(plans, 1);
  EXPECT_EQ(follows, 1);
}
