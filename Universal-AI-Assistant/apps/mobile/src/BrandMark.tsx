import React, { useEffect, useRef } from "react";
import { Animated, View } from "react-native";

export default function BrandMark() {
  const pulse = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(pulse,{toValue:1,duration:1500,useNativeDriver:true}),
      Animated.timing(pulse,{toValue:0,duration:1500,useNativeDriver:true})
    ]));
    loop.start();
    return () => loop.stop();
  },[pulse]);
  const scale = pulse.interpolate({inputRange:[0,1],outputRange:[1,1.055]});
  const opacity = pulse.interpolate({inputRange:[0,1],outputRange:[0.72,1]});
  return <Animated.View style={{width:42,height:42,borderRadius:14,backgroundColor:"#172b4d",borderWidth:1,borderColor:"#719eff",alignItems:"center",justifyContent:"center",transform:[{scale}],opacity}}>
    <View style={{width:22,height:22,alignItems:"center",justifyContent:"center"}}>
      <View style={{position:"absolute",width:20,height:2,backgroundColor:"#91baff",transform:[{rotate:"45deg"}]}}/>
      <View style={{position:"absolute",width:20,height:2,backgroundColor:"#91baff",transform:[{rotate:"-45deg"}]}}/>
      <View style={{width:9,height:9,borderRadius:5,backgroundColor:"#f0f6ff",borderWidth:2,borderColor:"#80aaff"}}/>
      {[[0,-10],[10,0],[0,10],[-10,0]].map(([x,y],i)=><View key={i} style={{position:"absolute",left:11+x-3,top:11+y-3,width:6,height:6,borderRadius:4,backgroundColor:"#6f9ff0",borderWidth:1,borderColor:"#dceaff"}}/>)}
    </View>
  </Animated.View>;
}
